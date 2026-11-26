import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone

from money.models import Budget, Category, CategoryTemplate, Income, OpeningBalance
from money.rules import (
    MAX_BALANCE_MINOR,
    MAX_CATEGORIES,
    SOURCES,
    MoneyConflict,
    MoneyInputError,
    amount,
    category_name,
    check_revision,
    validate_date,
    validate_token,
)


def _same(record, fields):
    if any(getattr(record, key) != value for key, value in fields.items()):
        raise MoneyConflict("This save token was already used with different values.")
    return record


def _funds(owner, *, lock=False):
    records = OpeningBalance.objects.filter(owner=owner, currency="PKR")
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


def _check_balance(funds, *, opening=None, extra=0):
    if (funds.amount_minor if opening is None else opening) + _total(
        funds.income.all()
    ) + extra > MAX_BALANCE_MINOR:
        raise MoneyInputError(
            {"amount_minor": "This would exceed the supported funds-history total."}
        )


@transaction.atomic
def set_opening_balance(*, owner, amount_minor, start_date, revision, save_token):
    amount(amount_minor, "amount_minor")
    validate_date(start_date, "start_date", today=timezone.localdate())
    validate_token(save_token)
    get_user_model().objects.select_for_update(no_key=True).get(pk=owner.pk)
    funds = _funds(owner, lock=True)
    fields = {"amount_minor": amount_minor, "start_date": start_date}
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
    _check_balance(funds, opening=amount_minor)
    funds.amount_minor = amount_minor
    _advance(funds, save_token)
    return funds


@transaction.atomic
def add_income(*, owner, amount_minor, received_date, source, revision, save_token):
    amount(amount_minor, "amount_minor", positive=True)
    validate_date(received_date, "received_date", today=timezone.localdate())
    validate_token(save_token)
    if not isinstance(source, str) or source not in {item[0] for item in SOURCES}:
        raise MoneyInputError({"source": "Choose Salary, Freelance or Other."})
    funds = _funds(owner, lock=True)
    if funds is None:
        raise MoneyInputError({"amount_minor": "Set your opening funds first."})
    fields = {"amount_minor": amount_minor, "received_date": received_date, "source": source}
    existing = funds.income.filter(create_token=save_token).first()
    if existing is not None:
        return _same(existing, fields)
    check_revision(funds, revision)
    if received_date < funds.start_date:
        raise MoneyInputError({"received_date": "Receipt cannot precede the history start date."})
    _check_balance(funds, extra=amount_minor)
    income = Income.objects.create(funds=funds, create_token=save_token, **fields)
    _advance(funds)
    return income


@transaction.atomic
def funds_summary(owner, as_of=None):
    as_of = as_of or timezone.localdate()
    validate_date(as_of, "as_of", today=timezone.localdate())
    funds = _funds(owner, lock=True)
    if funds is None:
        return {"opening": None, "as_of": as_of, "currency": "PKR"}
    if as_of < funds.start_date:
        raise MoneyInputError({"as_of": "Choose a date on or after your history start."})
    income = _total(funds.income.filter(received_date__lte=as_of))
    return {
        "opening": funds,
        "as_of": as_of,
        "currency": funds.currency,
        "opening_minor": funds.amount_minor,
        "income_minor": income,
        "available_minor": funds.amount_minor + income,
        "revision": funds.revision,
    }


@transaction.atomic
def create_budget(*, owner, month, planned_limit_minor, save_token):
    validate_date(month, "month", today=timezone.localdate(), future=True)
    validate_token(save_token)
    if month.day != 1:
        raise MoneyInputError({"month": "Choose a calendar month starting on its first day."})
    if planned_limit_minor is not None:
        amount(planned_limit_minor, "planned_limit_minor")
    funds = _funds(owner, lock=True)
    if funds is None:
        raise MoneyInputError({"month": "Set your opening funds first."})
    fields = {"month": month, "planned_limit_minor": planned_limit_minor}
    existing = Budget.objects.filter(owner=owner, create_token=save_token).first()
    if existing is not None:
        return _same(existing, fields)
    if month < funds.start_date.replace(day=1):
        raise MoneyInputError({"month": "Choose the opening month or a later month."})
    if Budget.objects.filter(owner=owner, currency="PKR", month=month).exists():
        raise MoneyConflict("You already have a budget for this month.")
    names = {}
    for template in CategoryTemplate.objects.filter(active=True)[: MAX_CATEGORIES + 1]:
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
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget_id)
    category = get_object_or_404(Category, budget=budget, pk=category_id)
    check_revision(budget, revision)
    if category.normalized_name == "other":
        raise MoneyInputError({"name": "Other cannot be removed."})
    # shortcut: move expense/refund attribution here when their tables arrive in slice 7.
    category.delete()
    _advance(budget)


@transaction.atomic
def budget_summary(owner, budget):
    funds = _funds(owner, lock=True)
    budget = get_object_or_404(Budget.objects.select_for_update(), owner=owner, pk=budget.pk)
    before = _total(funds.income.filter(received_date__lt=budget.month))
    income = _total(
        funds.income.filter(received_date__gte=budget.month, received_date__lte=budget.ends_on)
    )
    categories = list(budget.categories.all())
    planned = sum(category.planned_minor for category in categories)
    available = funds.amount_minor + before + income
    limit = budget.planned_limit_minor
    prior = Budget.objects.filter(
        owner=owner, currency=budget.currency, month__lt=budget.month
    ).first()
    return {
        "budget": budget,
        "categories": categories,
        "currency": budget.currency,
        "history_start": funds.start_date,
        "opening_minor": funds.amount_minor + before,
        "income_minor": income,
        "available_minor": available,
        "planned_minor": planned,
        "unallocated_minor": None if limit is None else limit - planned,
        "over_limit_minor": 0 if limit is None else max(0, planned - limit),
        "over_funds_minor": max(0, planned - available),
        "prior_budget": prior,
        "opening_as_of": max(funds.start_date, budget.month - timedelta(days=1)),
    }
