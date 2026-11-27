from currency import format_money
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from money.models import Budget, OpeningBalance
from money.services import budget_summary, expense_records


def category_chart(summary):
    rows = [
        {"label": category.name, "planned": category.planned_minor, "actual": category.net_minor}
        for category in summary["categories"]
    ]
    rows.extend(
        {
            "label": f"{row['name']} · {row['source_month']:%B %Y}",
            "planned": 0,
            "actual": row["net_minor"],
        }
        for row in summary["prior_category_refunds"]
    )
    rows = [row for row in rows if row["planned"] or row["actual"]]
    rows.sort(key=lambda row: max(row["planned"], abs(row["actual"])), reverse=True)
    rows = rows[:12]
    if not rows:
        return None
    return {
        "currency": summary["currency"],
        "labels": [row["label"] for row in rows],
        "series": [
            {
                "label": label,
                "amounts_minor": [row[key] for row in rows],
                "formatted_amounts": [format_money(row[key], summary["currency"]) for row in rows],
            }
            for key, label in (("planned", "Planned"), ("actual", "Net actual"))
        ],
    }


@transaction.atomic
def dashboard_summary(owner, *, budget_id=None, refund_page=1):
    budgets = Budget.objects.filter(owner=owner)
    if budget_id is not None:
        selected = get_object_or_404(budgets, pk=budget_id)
    else:
        current_month = timezone.localdate().replace(day=1)
        selected = budgets.filter(month=current_month).first()
        if selected is None:
            selected = budgets.filter(month__lt=current_month).first()
        if selected is None:
            selected = budgets.first()
    if selected is None:
        return {
            "summary": None,
            "periods": [],
            "recent_expenses": [],
            "chart": None,
            "funds_initialized": OpeningBalance.objects.filter(
                owner=owner, currency=owner.preferred_currency
            ).exists(),
        }
    periods = list(budgets[:24])
    if selected.pk not in {budget.pk for budget in periods}:
        periods.append(selected)
    summary = budget_summary(owner, selected, refund_page=refund_page)
    recent = list(expense_records(owner).filter(budget=selected)[:10])
    return {
        "summary": summary,
        "periods": periods,
        "recent_expenses": recent,
        "chart": category_chart(summary),
        "funds_initialized": True,
    }
