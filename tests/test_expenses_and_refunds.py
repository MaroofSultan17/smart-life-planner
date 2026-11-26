import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.db import OperationalError, close_old_connections, connections
from django.test import Client
from django.urls import reverse
from money.models import Category, Expense, Refund
from money.rules import MoneyConflict, MoneyInputError
from money.services import (
    add_income,
    add_refund,
    budget_summary,
    create_budget,
    funds_summary,
    remove_category,
    remove_expense,
    save_expense,
    set_opening_balance,
)
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def history(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("spending@example.com", "Cedar!River-Route-48")
    funds = set_opening_balance(
        owner=user,
        amount_minor=2_000_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    add_income(
        owner=user,
        amount_minor=5_000_000,
        received_date=date(2026, 1, 1),
        source="salary",
        revision=1,
        save_token=uuid.uuid4(),
    )
    january = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=7_000_000, save_token=uuid.uuid4()
    )
    february = create_budget(
        owner=user, month=date(2026, 2, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    return user, funds, january, february


def spend(history, amount=3_000_000, token=None):
    user, _, budget, _ = history
    budget.refresh_from_db()
    category = Category.objects.filter(budget=budget).first()
    return save_expense(
        owner=user,
        budget_id=budget.pk,
        category_id=category.pk,
        amount_minor=amount,
        spent_on=date(2026, 1, 10),
        description="Purchase",
        revision=budget.revision,
        save_token=token or uuid.uuid4(),
    )


def refund(history, expense, amount, received_date=date(2026, 1, 20), token=None, revision=None):
    expense.refresh_from_db()
    return add_refund(
        owner=history[0],
        expense_id=expense.pk,
        amount_minor=amount,
        received_date=received_date,
        revision=revision or expense.revision,
        save_token=token or uuid.uuid4(),
    )


def test_canonical_balance_carry_category_and_historical_correction(history):
    user, _, january, february = history
    expense = spend(history)
    refund(history, expense, 200_000)
    assert funds_summary(user)["available_minor"] == 4_200_000
    assert budget_summary(user, february)["opening_minor"] == 4_200_000
    expense.refresh_from_db()
    save_expense(
        owner=user,
        budget_id=january.pk,
        expense_id=expense.pk,
        category_id=expense.category_id,
        amount_minor=2_900_000,
        spent_on=expense.spent_on,
        description="Correction",
        revision=expense.revision,
        save_token=uuid.uuid4(),
    )
    assert funds_summary(user)["available_minor"] == 4_300_000
    assert budget_summary(user, february)["opening_minor"] == 4_300_000
    assert funds_summary(user, date(2026, 1, 15))["available_minor"] == 4_100_000


def test_cross_period_refund_keeps_original_category_distinct(history):
    user, _, january, february = history
    expense = spend(history, 1_000_000)
    refund(history, expense, 200_000, date(2026, 2, 5))
    jan = budget_summary(user, january)
    feb = budget_summary(user, february)
    assert jan["refunds_minor"] == 0 and jan["spending_minor"] == 1_000_000
    assert feb["opening_minor"] == 6_000_000 and feb["available_minor"] == 6_200_000
    assert feb["net_spending_minor"] == -200_000
    assert feb["prior_category_refunds"][0]["category_id"] == expense.category_id
    assert all(category.refunds_minor == 0 for category in feb["categories"])


def test_replay_fresh_identical_and_stale_expense(history):
    token = uuid.uuid4()
    first = spend(history, token=token)
    assert spend(history, token=token).pk == first.pk
    assert spend(history).pk != first.pk
    with pytest.raises(MoneyConflict):
        save_expense(
            owner=history[0],
            budget_id=first.budget_id,
            expense_id=first.pk,
            category_id=first.category_id,
            amount_minor=1,
            spent_on=first.spent_on,
            description="Stale",
            revision=0,
            save_token=uuid.uuid4(),
        )
    assert Expense.objects.count() == 2


def test_refund_full_partial_replay_and_protected_purchase(history):
    expense = spend(history, 1_000_000)
    token = uuid.uuid4()
    original_revision = expense.revision
    first = refund(history, expense, 200_000, token=token)
    assert refund(history, expense, 200_000, token=token, revision=original_revision).pk == first.pk
    refund(history, expense, 800_000)
    with pytest.raises(MoneyInputError):
        refund(history, expense, 1)
    expense.refresh_from_db()
    with pytest.raises(MoneyInputError):
        remove_expense(
            owner=history[0],
            budget_id=expense.budget_id,
            expense_id=expense.pk,
            revision=expense.revision,
        )
    with pytest.raises(MoneyInputError):
        save_expense(
            owner=history[0],
            budget_id=expense.budget_id,
            expense_id=expense.pk,
            category_id=expense.category_id,
            amount_minor=999_999,
            spent_on=expense.spent_on,
            description="Correction",
            revision=expense.revision,
            save_token=uuid.uuid4(),
        )
    assert Refund.objects.count() == 2


def test_category_move_preserves_refunds_and_invalidates_old_expense_form(history):
    user, _, january, february = history
    expense = spend(history, 1_000_000)
    refund(history, expense, 100_000, date(2026, 2, 1))
    expense.refresh_from_db()
    old_revision = expense.revision
    january.refresh_from_db()
    remove_category(
        owner=user, budget_id=january.pk, category_id=expense.category_id, revision=january.revision
    )
    expense.refresh_from_db()
    assert expense.category.normalized_name == "other" and expense.revision > old_revision
    assert expense.refunds.get().amount_minor == 100_000
    assert budget_summary(user, february)["prior_category_refunds"][0]["name"] == "Other"
    assert funds_summary(user)["available_minor"] == 6_100_000


def test_unreffunded_removal_preserves_replay_tombstone_and_balance(history):
    expense = spend(history)
    remove_expense(
        owner=history[0],
        budget_id=expense.budget_id,
        expense_id=expense.pk,
        revision=expense.revision,
    )
    expense.refresh_from_db()
    assert expense.deleted_at is not None
    assert funds_summary(history[0])["available_minor"] == 7_000_000
    assert spend(history, token=expense.create_token).pk == expense.pk
    assert Expense.objects.count() == 1


@pytest.mark.parametrize("amount", [0, -1, True, 1.2, 1_000_000_001])
def test_invalid_expenses_do_not_write(history, amount):
    with pytest.raises(MoneyInputError):
        spend(history, amount)
    assert not Expense.objects.exists()


def test_exact_zero_and_one_minor_unit_shortage(history):
    spend(history, 7_000_000)
    assert funds_summary(history[0])["available_minor"] == 0
    spend(history, 1)
    assert funds_summary(history[0])["available_minor"] == -1


def test_api_owner_csrf_cross_budget_dates_and_methods(history):
    user, _, january, february = history
    api = APIClient()
    api.force_login(user)
    category = Category.objects.filter(budget=january).first()
    payload = {
        "budget_id": january.pk,
        "category_id": category.pk,
        "amount_minor": 100,
        "spent_on": "2026-01-10",
        "description": "Private purchase",
        "revision": 1,
        "save_token": str(uuid.uuid4()),
        "owner": 999,
    }
    created = api.post("/api/v1/expenses/", payload, format="json")
    assert created.status_code == 201
    assert api.post("/api/v1/expenses/", payload, format="json").status_code == 200
    url = f"/api/v1/expenses/{created.data['id']}/"
    csrf = APIClient(enforce_csrf_checks=True)
    csrf.force_login(user)
    assert csrf.post(url + "refunds/", {}, format="json").status_code == 403
    assert (
        api.patch(
            url,
            {
                "category_id": Category.objects.filter(budget=february).first().pk,
                "revision": 1,
                "save_token": str(uuid.uuid4()),
            },
            format="json",
        ).status_code
        == 404
    )
    assert (
        api.patch(
            url,
            {"spent_on": "2026-02-01", "revision": 1, "save_token": str(uuid.uuid4())},
            format="json",
        ).status_code
        == 422
    )
    other = get_user_model().objects.create_user("foreign-expense@example.com", "pw")
    api.force_login(other)
    assert api.get(url).status_code == 404
    assert api.get(url + "refunds/").status_code == 404
    assert api.get("/api/v1/expenses/").data["count"] == 0


def test_expense_mutation_failure_rolls_back(history):
    with patch(
        "money.services._check_balance", side_effect=MoneyInputError({"amount_minor": "Limit"})
    ):
        with pytest.raises(MoneyInputError):
            spend(history)
    assert not Expense.objects.exists()


def test_historical_daily_limit_rejects_write_even_when_latest_balance_would_fit(history):
    user, funds, _, _ = history
    spend(history, 1)
    funds.refresh_from_db()
    with patch("money.services.MAX_BALANCE_MINOR", 7_000_000):
        with pytest.raises(MoneyInputError):
            add_income(
                owner=user,
                amount_minor=1,
                received_date=date(2026, 1, 1),
                source="other",
                revision=funds.revision,
                save_token=uuid.uuid4(),
            )
    assert funds_summary(user)["available_minor"] == 6_999_999


def test_category_move_failure_restores_original_purchase_and_refund(history):
    user, _, january, _ = history
    expense = spend(history, 100)
    refund(history, expense, 10)
    original = expense.category_id
    january.refresh_from_db()
    with patch("money.services.Category.delete", side_effect=OperationalError("test")):
        with pytest.raises(OperationalError):
            remove_category(
                owner=user, budget_id=january.pk, category_id=original, revision=january.revision
            )
    expense.refresh_from_db()
    assert expense.category_id == original and expense.refunds.get().amount_minor == 10


def test_html_expense_and_refund_validation_preserves_input_and_requires_csrf(history):
    user, _, january, _ = history
    client = Client()
    client.force_login(user)
    url = reverse("money:expense_create", args=[january.pk])
    assert client.get(url).status_code == 200
    category = Category.objects.filter(budget=january).first()
    data = {
        "category_id": category.pk,
        "amount_minor": "10.001",
        "spent_on": "2026-01-10",
        "description": "Keep my entered description",
        "revision": january.revision,
        "save_token": str(uuid.uuid4()),
    }
    response = client.post(url, data)
    assert response.context["form"].errors["amount_minor"]
    assert b"Keep my entered description" in response.content
    data["amount_minor"] = "10.00"
    assert client.post(url, data).status_code == 302
    expense = Expense.objects.get()
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(user)
    assert csrf.post(url, data).status_code == 403
    assert (
        csrf.post(reverse("money:refund_create", args=[january.pk, expense.pk]), {}).status_code
        == 403
    )
    assert (
        csrf.post(reverse("money:expense_delete", args=[january.pk, expense.pk]), {}).status_code
        == 403
    )


def test_refund_dates_purchase_edit_and_api_history(history):
    expense = spend(history, 100)
    with pytest.raises(MoneyInputError):
        refund(history, expense, 1, date(2026, 1, 9))
    with pytest.raises(MoneyInputError):
        refund(history, expense, 1, date(2100, 1, 1))
    api = APIClient()
    api.force_login(history[0])
    url = f"/api/v1/expenses/{expense.pk}/"
    payload = {
        "amount_minor": 10,
        "received_date": "2026-01-20",
        "revision": 1,
        "save_token": str(uuid.uuid4()),
    }
    assert api.post(url + "refunds/", payload, format="json").status_code == 201
    assert api.post(url + "refunds/", payload, format="json").status_code == 200
    assert api.get(url).data["refundable_minor"] == 90
    assert api.get(url + "refunds/").data["count"] == 1
    assert api.delete(url, {"revision": 2}, format="json").status_code == 422
    assert (
        api.patch(
            url,
            {"spent_on": "2026-01-21", "revision": 2, "save_token": str(uuid.uuid4())},
            format="json",
        ).status_code
        == 422
    )
    assert api.delete(url + "refunds/").status_code == 405


def test_earlier_refund_categories_are_paginated_without_losing_totals(history):
    user, _, january, february = history
    categories = [
        Category(
            budget=january,
            name=f"Historical {index}",
            normalized_name=f"historical {index}",
            planned_minor=0,
            create_token=uuid.uuid4(),
            last_save_token=uuid.uuid4(),
        )
        for index in range(26)
    ]
    Category.objects.bulk_create(categories)
    purchases = [
        Expense(
            budget=january,
            category=category,
            amount_minor=1,
            spent_on=date(2026, 1, 10),
            description="",
            create_token=uuid.uuid4(),
            last_save_token=uuid.uuid4(),
        )
        for category in categories
    ]
    Expense.objects.bulk_create(purchases)
    Refund.objects.bulk_create(
        [
            Refund(
                expense=expense,
                amount_minor=1,
                received_date=date(2026, 2, 1),
                create_token=uuid.uuid4(),
            )
            for expense in purchases
        ]
    )
    first = budget_summary(user, february)
    second = budget_summary(user, february, refund_page=2)
    assert first["prior_refund_category_count"] == 26
    assert len(first["prior_category_refunds"]) == 25 and len(second["prior_category_refunds"]) == 1
    assert first["refunds_minor"] == 26 and second["refunds_minor"] == 26


@pytest.mark.django_db(transaction=True)
def test_concurrent_refunds_cannot_over_refund(history):
    expense = spend(history, 100)
    barrier = Barrier(2)
    revision = expense.revision

    def submit(_):
        close_old_connections()
        try:
            barrier.wait(timeout=15)
            try:
                add_refund(
                    owner=history[0],
                    expense_id=expense.pk,
                    amount_minor=70,
                    received_date=date(2026, 1, 20),
                    revision=revision,
                    save_token=uuid.uuid4(),
                )
                return True
            except MoneyConflict:
                return False
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(submit, range(2))) == 1
    assert Refund.objects.get().amount_minor == 70
