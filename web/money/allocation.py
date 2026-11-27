from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404

from money.models import Budget
from money.rules import MAX_CATEGORIES, MoneyConflict, MoneyInputError, amount, validate_token
from money.services import _advance, budget_summary, funds_summary

GROUPS = ("needs", "wants", "savings")


def calculate_allocation(base_minor, mode, percentages, rows):
    """Allocate exact group targets; category amounts always come from the user."""
    amount(base_minor, "base_minor", positive=True)
    if mode not in {"groups", "direct"}:
        raise MoneyInputError({"mode": "Choose groups or direct amounts."})
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_CATEGORIES:
        raise MoneyInputError({"categories": "Review between 1 and 200 categories."})
    targets = {}
    if mode == "groups":
        if not isinstance(percentages, dict) or set(percentages) != set(GROUPS):
            raise MoneyInputError({"percentages": "Enter needs, wants and savings percentages."})
        if any(
            type(value) is not int or not 0 <= value <= 10_000 for value in percentages.values()
        ):
            raise MoneyInputError({"percentages": "Use percentages from 0 to 100."})
        total = sum(percentages.values())
        if total > 10_000:
            raise MoneyInputError({"percentages": "Percentages cannot exceed 100% in total."})
        targets = {group: base_minor * percentages[group] // 10_000 for group in GROUPS}
        target = base_minor * total // 10_000
        recipient = (
            "savings"
            if total == 10_000
            else next((group for group in reversed(GROUPS) if percentages[group]), None)
        )
        if recipient:
            targets[recipient] += target - sum(targets.values())
    elif percentages:
        raise MoneyInputError({"percentages": "Direct amounts do not use percentages."})
    seen = set()
    used = dict.fromkeys(GROUPS, 0)
    for row in rows:
        category_id = row.get("category_id")
        if type(category_id) is not int or category_id < 1 or category_id in seen:
            raise MoneyInputError({"categories": "Review each category once."})
        seen.add(category_id)
        amount(row.get("planned_minor"), "categories")
        group = row.get("group", "")
        if mode == "groups":
            if group not in GROUPS:
                raise MoneyInputError({"categories": "Choose a group for each category."})
            used[group] += row["planned_minor"]
        elif group:
            raise MoneyInputError({"categories": "Direct amounts do not use groups."})
    allocated = sum(row["planned_minor"] for row in rows)
    if allocated > base_minor or any(used[group] > targets[group] for group in targets):
        raise MoneyInputError({"categories": "Category plans exceed the base or a group target."})
    return {
        "allocated_minor": allocated,
        "unallocated_minor": base_minor - allocated,
        "groups": [
            {"name": group, "target_minor": target, "unallocated_minor": target - used[group]}
            for group, target in targets.items()
        ],
    }


@transaction.atomic
def allocation_preview(
    *,
    owner,
    budget_id,
    base_minor,
    mode,
    percentages,
    categories,
    revision,
    funds_revision,
    save_token,
    apply=False,
):
    validate_token(save_token)
    budget = get_object_or_404(Budget, owner=owner, pk=budget_id)
    summary = budget_summary(owner, budget)
    budget = summary["budget"]
    current = {category.pk: category for category in summary["categories"]}
    result = calculate_allocation(base_minor, mode, percentages, categories)
    if any(row["category_id"] not in current for row in categories):
        raise Http404
    if set(current) != {row["category_id"] for row in categories}:
        raise MoneyInputError(
            {"categories": "Review every current category, including zero plans."}
        )
    inputs = {
        "base_minor": base_minor,
        "mode": mode,
        "percentages": percentages,
        "categories": categories,
    }
    if apply and budget.last_save_token == save_token:
        if budget.revision == revision + 1 and budget.allocation_plan == inputs:
            return result
        raise MoneyConflict("This allocation was already applied or changed. Reload and review.")
    if (
        type(revision) is not int
        or type(funds_revision) is not int
        or (revision != budget.revision or funds_revision != summary["funds_revision"])
    ):
        raise MoneyConflict("Funds or category plans changed. Reload and preview again.")
    available = funds_summary(owner, currency=budget.currency)["available_minor"]
    if base_minor > max(0, min(available, summary["available_minor"])):
        raise MoneyInputError(
            {"base_minor": "Base exceeds the recorded funds available now or in this month."}
        )
    result["categories"] = [
        dict(
            row,
            name=current[row["category_id"]].name,
            previous_minor=current[row["category_id"]].planned_minor,
        )
        for row in categories
    ]
    if apply:
        for row in categories:
            category = current[row["category_id"]]
            category.planned_minor = row["planned_minor"]
            category.save(update_fields=["planned_minor"])
        budget.allocation_plan = inputs
        _advance(budget, save_token)
    return result
