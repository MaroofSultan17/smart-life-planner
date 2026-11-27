import uuid
from collections import defaultdict
from datetime import timedelta

from currency import CURRENCY_MINOR_DIGITS
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from money.models import (
    BUDGET_TYPES,
    Budget,
    Category,
    CategoryTemplate,
    Expense,
    Income,
    OpeningBalance,
    Refund,
)
from money.rules import (
    MAX_BALANCE_MINOR,
    MAX_CATEGORIES,
    SOURCES,
    MoneyConflict,
    MoneyInputError,
    amount,
    category_name,
    check_revision,
    savings_basis_points,
    validate_date,
    validate_token,
)


def _same(record, fields):
    if any(getattr(record, key) != value for key, value in fields.items()):
        raise MoneyConflict("This save token was already used with different values.")
    return record


def selected_currency(owner, currency=None):
    currency = owner.preferred_currency if currency is None else currency
    if not isinstance(currency, str) or currency not in CURRENCY_MINOR_DIGITS:
        raise MoneyInputError({"currency": "Choose a supported currency."})
    return currency


def _funds(owner, *, currency=None, lock=False):
    records = OpeningBalance.objects.filter(
        owner=owner, currency=selected_currency(owner, currency)
    )
    if lock:
        records = records.select_for_update()
    return records.first()


def _total(income):
    return income.aggregate(total=Sum("amount_minor"))["total"] or 0


def _advance(record, token=None):
    record.revision += 1
    if token is not None:
        record.last_save_token = token
    record.save()


def _check_balance(funds):
    # Group by date so historical edits validate every daily closing balance, not just today's.
    movements = defaultdict(int)  # signed minor units per day
    sources = [
        (funds.income.all(), "received_date", 1),
        (
            Expense.objects.filter(
                budget__owner=funds.owner, budget__currency=funds.currency, deleted_at__isnull=True
            ),
            "spent_on",
            -1,
        ),
        (
            Refund.objects.filter(
                expense__budget__owner=funds.owner, expense__budget__currency=funds.currency
            ),
            "received_date",
            1,
        ),
    ]
    for records, field, sign in sources:
        for row in records.order_by().values(field).annotate(total=Sum("amount_minor")):
            movements[row[field]] += sign * row["total"]
    balance = funds.amount_minor
    for day in sorted(movements):
        balance += movements[day]
        if abs(balance) > MAX_BALANCE_MINOR:
            raise MoneyInputError(
                {"amount_minor": "This would exceed the supported funds-history total."}
            )


def _movements(funds, *, start=None, end=None):
    sources = {
        "income_minor": (funds.income.all(), "received_date"),
        "spending_minor": (
            Expense.objects.filter(
                budget__owner=funds.owner, budget__currency=funds.currency, deleted_at__isnull=True
            ),
            "spent_on",
        ),
        "refunds_minor": (
            Refund.objects.filter(
                expense__budget__owner=funds.owner, expense__budget__currency=funds.currency
            ),
            "received_date",
        ),
    }
    totals = {}
    for key, (records, field) in sources.items():
        if start is not None:
            records = records.filter(**{field + "__gte": start})
        if end is not None:
            records = records.filter(**{field + "__lte": end})
        totals[key] = _total(records)
    return totals


def _balance(opening, totals):
    return opening + totals["income_minor"] + totals["refunds_minor"] - totals["spending_minor"]


@transaction.atomic
def set_opening_balance(*, owner, amount_minor, start_date, revision, save_token, currency=None):
    amount(amount_minor, "amount_minor")
    validate_date(start_date, "start_date", today=timezone.localdate())
    validate_token(save_token)
    get_user_model().objects.select_for_update(no_key=True).get(pk=owner.pk)
    currency = selected_currency(owner, currency)
    funds = _funds(owner, currency=currency, lock=True)
    fields = {"amount_minor": amount_minor, "start_date": start_date, "currency": currency}
    if funds is None:
        if type(revision) is not int or revision != 0:
            raise MoneyConflict("Reload before setting opening funds.")
        return OpeningBalance.objects.create(
            owner=owner, create_token=save_token, last_save_token=save_token, **fields
        )
    if save_token in {funds.create_token, funds.last_save_token}:
        return _same(funds, fields)
    check_revision(funds, revision)
    if funds.start_date != start_date:
        raise MoneyInputError({"start_date": "The history start date cannot be changed."})
    funds.amount_minor = amount_minor
    _check_balance(funds)
    _advance(funds, save_token)
    return funds


@transaction.atomic
def add_income(*, owner, amount_minor, received_date, source, revision, save_token, currency=None):
    amount(amount_minor, "amount_minor", positive=True)
    validate_date(received_date, "received_date", today=timezone.localdate())
    validate_token(save_token)
    if not isinstance(source, str) or source not in {item[0] for item in SOURCES}:
        raise MoneyInputError({"source": "Choose Salary, Freelance or Other."})
    funds = _funds(owner, currency=currency, lock=True)
    if funds is None:
        raise MoneyInputError({"amount_minor": "Set your opening funds first."})
    fields = {"amount_minor": amount_minor, "received_date": received_date, "source": source}
    existing = funds.income.filter(create_token=save_token).first()
    if existing is not None:
        return _same(existing, fields)
    check_revision(funds, revision)
    if received_date < funds.start_date:
        raise MoneyInputError({"received_date": "Receipt cannot precede the history start date."})
    income = Income.objects.create(funds=funds, create_token=save_token, **fields)
    _check_balance(funds)
    _advance(funds)
    return income


@transaction.atomic
def funds_summary(owner, as_of=None, currency=None):
    as_of = as_of or timezone.localdate()
    validate_date(as_of, "as_of", today=timezone.localdate())
    currency = selected_currency(owner, currency)
    funds = _funds(owner, currency=currency, lock=True)
    if funds is None:
        return {"opening": None, "as_of": as_of, "currency": currency}
    if as_of < funds.start_date:
        raise MoneyInputError({"as_of": "Choose a date on or after your history start."})
    totals = _movements(funds, end=as_of)
    return {
        "opening": funds,
        "as_of": as_of,
        "currency": funds.currency,
        "opening_minor": funds.amount_minor,
        **totals,
        "available_minor": _balance(funds.amount_minor, totals),
        "revision": funds.revision,
    }


@transaction.atomic
def create_budget(
    *, owner, month, planned_limit_minor, save_token, currency=None, budget_type="general"
):
    validate_date(month, "month", today=timezone.localdate(), future=True)
    validate_token(save_token)
    if month.day != 1:
        raise MoneyInputError({"month": "Choose a calendar month starting on its first day."})
    if planned_limit_minor is not None:
        amount(planned_limit_minor, "planned_limit_minor")
    if budget_type not in dict(BUDGET_TYPES):
        raise MoneyInputError({"budget_type": "Choose a budget type."})
    currency = selected_currency(owner, currency)
    funds = _funds(owner, currency=currency, lock=True)
    if funds is None:
        raise MoneyInputError({"month": "Set your opening funds first."})
    fields = {
        "month": month,
        "planned_limit_minor": planned_limit_minor,
        "currency": currency,
        "budget_type": budget_type,
    }
    existing = Budget.objects.filter(owner=owner, create_token=save_token).first()
    if existing is not None:
        return _same(existing, fields)
    if month < funds.start_date.replace(day=1):
        raise MoneyInputError({"month": "Choose the opening month or a later month."})
    if Budget.objects.filter(owner=owner, currency=currency, month=month).exists():
        raise MoneyConflict("You already have a budget for this month.")
    names = {}
    templates = CategoryTemplate.objects.filter(active=True, budget_type=budget_type)
    for template in templates[: MAX_CATEGORIES + 1]:
        name, normalized = category_name(template.name)
        names[normalized] = name
    names["other"] = "Other"
    if len(names) > MAX_CATEGORIES:
        raise MoneyInputError({"month": "Too many default categories. Contact an administrator."})
    budget = Budget.objects.create(
        owner=owner, create_token=save_token, last_save_token=save_token, **fields
    )
    Category.objects.bulk_create(
        [
            Category(
                budget=budget,
                name=name,
                normalized_name=normalized,
                create_token=uuid.uuid4(),
                last_save_token=uuid.uuid4(),
            )
            for normalized, name in names.items()
        ]
    )
    return budget


@transaction.atomic
def update_budget(*, owner, budget_id, planned_limit_minor, revision, save_token):
    validate_token(save_token)
    if planned_limit_minor is not None:
        amount(planned_limit_minor, "planned_limit_minor")
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    if budget.last_save_token == save_token:
        return _same(budget, {"planned_limit_minor": planned_limit_minor})
    check_revision(budget, revision)
    budget.planned_limit_minor = planned_limit_minor
    _advance(budget, save_token)
    return budget


@transaction.atomic
def save_category(*, owner, budget_id, name, planned_minor, revision, save_token, category_id=None):
    amount(planned_minor, "planned_minor")
    name, normalized = category_name(name)
    validate_token(save_token)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    category = None
    fields = {"name": name, "normalized_name": normalized, "planned_minor": planned_minor}
    if category_id is not None:
        category = get_object_or_404(Category, budget=budget, pk=category_id)
        if category.last_save_token == save_token:
            return _same(category, fields)
    else:
        existing = budget.categories.filter(create_token=save_token).first()
        if existing is not None:
            return _same(existing, fields)
    check_revision(budget, revision)
    if category is not None and category.normalized_name == "other" and normalized != "other":
        raise MoneyInputError({"name": "Other cannot be renamed."})
    if budget.categories.filter(normalized_name=normalized).exclude(pk=category_id).exists():
        raise MoneyInputError({"name": "A category with this name already exists."})
    if category is None:
        if budget.categories.count() >= MAX_CATEGORIES:
            raise MoneyInputError({"name": "A budget supports at most 200 categories."})
        category = Category.objects.create(
            budget=budget, create_token=save_token, last_save_token=save_token, **fields
        )
    else:
        for key, value in fields.items():
            setattr(category, key, value)
        category.last_save_token = save_token
        category.save()
    _advance(budget)
    return category


@transaction.atomic
def remove_category(*, owner, budget_id, category_id, revision):
    source = get_object_or_404(Budget, owner=owner, pk=budget_id)
    funds = _funds(owner, currency=source.currency, lock=True)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    category = get_object_or_404(Category, budget=budget, pk=category_id)
    check_revision(budget, revision)
    if category.normalized_name == "other":
        raise MoneyInputError({"name": "Other cannot be removed."})
    other = get_object_or_404(Category, budget=budget, normalized_name="other")
    moved = Expense.objects.filter(category=category).update(
        category=other, revision=F("revision") + 1
    )
    if moved:
        _advance(funds)
    category.delete()
    _advance(budget)


@transaction.atomic
def budget_summary(owner, budget, refund_page=1, *, refund_page_size=25):
    budget = get_object_or_404(Budget, owner=owner, pk=budget.pk)
    funds = _funds(owner, currency=budget.currency, lock=True)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget.pk)
    opening = _balance(funds.amount_minor, _movements(funds, end=budget.month - timedelta(days=1)))
    totals = _movements(funds, start=budget.month, end=budget.ends_on)
    categories = list(budget.categories.all())
    gross = dict(
        budget.expenses.filter(deleted_at__isnull=True)
        .order_by()
        .values_list("category_id")
        .annotate(total=Sum("amount_minor"))
    )
    refunds = Refund.objects.filter(
        expense__budget__owner=owner,
        expense__budget__currency=budget.currency,
        received_date__gte=budget.month,
        received_date__lte=budget.ends_on,
    )
    current_refunds = dict(
        refunds.filter(expense__budget=budget)
        .order_by()
        .values_list("expense__category_id")
        .annotate(total=Sum("amount_minor"))
    )
    for category in categories:
        category.spending_minor = gross.get(category.pk, 0)
        category.refunds_minor = current_refunds.get(category.pk, 0)
        category.net_minor = category.spending_minor - category.refunds_minor
        category.remaining_minor = category.planned_minor - category.net_minor
        category.over_plan_minor = max(0, -category.remaining_minor)
    earlier = (
        refunds.filter(expense__budget__month__lt=budget.month)
        .order_by("expense__budget__month", "expense__category_id")
        .values(
            category_id=F("expense__category_id"),
            name=F("expense__category__name"),
            source_month=F("expense__budget__month"),
        )
        .annotate(refunds_minor=Sum("amount_minor"))
    )
    earlier_page = Paginator(earlier, refund_page_size).get_page(refund_page)
    planned = sum(category.planned_minor for category in categories)
    available = _balance(opening, totals)
    net_spending = totals["spending_minor"] - totals["refunds_minor"]
    month_funds = opening + totals["income_minor"]
    limit = budget.planned_limit_minor
    prior = Budget.objects.filter(
        owner=owner, currency=budget.currency, month__lt=budget.month
    ).first()
    return {
        "budget": budget,
        "categories": categories,
        "currency": budget.currency,
        "history_start": funds.start_date,
        "opening_minor": opening,
        **totals,
        "available_minor": available,
        "funds_revision": funds.revision,
        "net_spending_minor": net_spending,
        "budget_remaining_minor": None if limit is None else limit - net_spending,
        "prior_category_refunds": [
            dict(row, net_minor=-row["refunds_minor"]) for row in earlier_page
        ],
        "refund_page": earlier_page.number,
        "refund_pages": earlier_page.paginator.num_pages,
        "prior_refund_category_count": earlier_page.paginator.count,
        "planned_minor": planned,
        "unallocated_minor": None if limit is None else limit - planned,
        "over_limit_minor": 0 if limit is None else max(0, planned - limit),
        "over_funds_minor": max(0, planned - available),
        # Savings = recorded money left after this month's net spending (not a transfer).
        "month_funds_minor": month_funds,
        "savings_minor": available,
        "savings_basis_points": savings_basis_points(available, month_funds),
        "overspent_minor": max(0, -available),
        "unplanned_minor": month_funds - planned,
        "overspent_categories": [cat.name for cat in categories if cat.over_plan_minor],
        "prior_budget": prior,
        "opening_as_of": max(funds.start_date, budget.month - timedelta(days=1)),
    }


def expense_records(owner, *, include_deleted=False):
    records = Expense.objects.filter(budget__owner=owner)
    if not include_deleted:
        records = records.filter(deleted_at__isnull=True)
    return (
        records.select_related("budget", "category")
        .annotate(refunded_minor=Sum("refunds__amount_minor", default=0))
        .order_by("-spent_on", "-pk")
    )


@transaction.atomic
def save_expense(
    *,
    owner,
    budget_id,
    category_id,
    amount_minor,
    spent_on,
    description,
    revision,
    save_token,
    expense_id=None,
):
    amount(amount_minor, "amount_minor", positive=True)
    validate_date(spent_on, "spent_on", today=timezone.localdate())
    validate_token(save_token)
    if not isinstance(description, str) or len(description.strip()) > 500:
        raise MoneyInputError({"description": "Use at most 500 characters."})
    source = get_object_or_404(Budget, owner=owner, pk=budget_id)
    funds = _funds(owner, currency=source.currency, lock=True)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    fields = {
        "category_id": category_id,
        "amount_minor": amount_minor,
        "spent_on": spent_on,
        "description": description.strip(),
    }
    expense = None
    if expense_id is not None:
        expense = get_object_or_404(
            Expense.objects.select_for_update(), budget=budget, pk=expense_id
        )
        if expense.last_save_token == save_token:
            return _same(expense, fields)
        if expense.deleted_at is not None:
            raise Http404
        check_revision(expense, revision)
    else:
        existing = budget.expenses.filter(create_token=save_token).first()
        if existing is not None:
            return _same(existing, fields)
        check_revision(budget, revision)
    get_object_or_404(Category, budget=budget, pk=category_id)
    if not max(funds.start_date, budget.month) <= spent_on <= budget.ends_on:
        raise MoneyInputError(
            {"spent_on": "Spending date must fall within this budget month and recorded history."}
        )
    if expense is None:
        expense = Expense.objects.create(
            budget=budget, create_token=save_token, last_save_token=save_token, **fields
        )
    else:
        refunded = _total(expense.refunds.all())
        if amount_minor < refunded:
            raise MoneyInputError(
                {"amount_minor": "Amount cannot be less than refunds already received."}
            )
        earliest = expense.refunds.order_by("received_date").first()
        if earliest is not None and spent_on > earliest.received_date:
            raise MoneyInputError(
                {"spent_on": "Purchase cannot move after an existing refund date."}
            )
        for field, value in fields.items():
            setattr(expense, field, value)
        _advance(expense, save_token)
    _check_balance(funds)
    _advance(funds)
    _advance(budget)
    return expense


@transaction.atomic
def remove_expense(*, owner, budget_id, expense_id, revision):
    source = get_object_or_404(Budget, owner=owner, pk=budget_id)
    funds = _funds(owner, currency=source.currency, lock=True)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    expense = get_object_or_404(
        Expense.objects.select_for_update(), budget=budget, pk=expense_id, deleted_at__isnull=True
    )
    check_revision(expense, revision)
    if expense.refunds.exists():
        raise MoneyInputError(
            {"amount_minor": "A refunded purchase cannot be removed. Its history must stay linked."}
        )
    expense.deleted_at = timezone.now()
    _advance(expense)
    _check_balance(funds)
    _advance(funds)
    _advance(budget)


@transaction.atomic
def add_refund(*, owner, expense_id, amount_minor, received_date, revision, save_token):
    amount(amount_minor, "amount_minor", positive=True)
    validate_date(received_date, "received_date", today=timezone.localdate())
    validate_token(save_token)
    source = get_object_or_404(Expense, pk=expense_id, budget__owner=owner, deleted_at__isnull=True)
    funds = _funds(owner, currency=source.budget.currency, lock=True)
    budget = Budget.objects.select_for_update().get(pk=source.budget_id)
    expense = Expense.objects.select_for_update().get(pk=source.pk)
    fields = {"amount_minor": amount_minor, "received_date": received_date}
    existing = expense.refunds.filter(create_token=save_token).first()
    if existing is not None:
        return _same(existing, fields)
    check_revision(expense, revision)
    if received_date < expense.spent_on:
        raise MoneyInputError({"received_date": "Refund cannot precede its purchase."})
    if _total(expense.refunds.all()) + amount_minor > expense.amount_minor:
        raise MoneyInputError(
            {"amount_minor": "Refund exceeds the purchase's remaining refundable amount."}
        )
    refund = Refund.objects.create(expense=expense, create_token=save_token, **fields)
    _check_balance(funds)
    _advance(expense)
    _advance(budget)
    _advance(funds)
    return refund
