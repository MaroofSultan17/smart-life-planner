import uuid
from datetime import date
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.db import OperationalError, connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from money.dashboard import dashboard_summary
from money.models import Category, Expense
from money.services import (
    add_income,
    add_refund,
    budget_summary,
    create_budget,
    save_expense,
    set_opening_balance,
)
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def history(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("dashboard@example.com", "Cedar!River-Route-48")
    set_opening_balance(
        owner=user,
        amount_minor=200_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    add_income(
        owner=user,
        amount_minor=100_000,
        received_date=date(2026, 1, 5),
        source="other",
        revision=1,
        save_token=uuid.uuid4(),
    )
    january = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=300_000, save_token=uuid.uuid4()
    )
    february = create_budget(
        owner=user, month=date(2026, 2, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    category = january.categories.first()
    expense = save_expense(
        owner=user,
        budget_id=january.pk,
        category_id=category.pk,
        amount_minor=300_001,
        spent_on=date(2026, 1, 10),
        description="Actual purchase",
        revision=1,
        save_token=uuid.uuid4(),
    )
    add_refund(
        owner=user,
        expense_id=expense.pk,
        amount_minor=100,
        received_date=date(2026, 2, 5),
        revision=1,
        save_token=uuid.uuid4(),
    )
    return user, january, february, expense


def test_dashboard_uses_canonical_selected_period_and_exact_chart(history):
    user, january, february, _ = history
    january_data = dashboard_summary(user, budget_id=january.pk)
    canonical = budget_summary(user, january)
    assert january_data["summary"]["available_minor"] == canonical["available_minor"] == -1
    assert january_data["chart"]["series"][1]["amounts_minor"] == [300_001]
    assert january_data["chart"]["series"][1]["formatted_amounts"] == ["PKR 3,000.01"]
    february_data = dashboard_summary(user, budget_id=february.pk)
    assert february_data["summary"]["available_minor"] == 99
    assert february_data["chart"]["series"][1]["amounts_minor"] == [-100]
    assert "January 2026" in february_data["chart"]["labels"][0]
    assert not february_data["recent_expenses"]


def test_recent_tied_dates_are_latest_ten_and_only_selected_month(history):
    user, january, february, _ = history
    category = january.categories.first()
    entries = [
        Expense(
            budget=january,
            category=category,
            amount_minor=1,
            spent_on=date(2026, 1, 20),
            description=str(index),
            create_token=uuid.uuid4(),
            last_save_token=uuid.uuid4(),
        )
        for index in range(12)
    ]
    Expense.objects.bulk_create(entries)
    data = dashboard_summary(user, budget_id=january.pk)
    assert [entry.pk for entry in data["recent_expenses"]] == [
        entry.pk for entry in entries[-10:][::-1]
    ]
    assert not dashboard_summary(user, budget_id=february.pk)["recent_expenses"]


def test_no_budget_no_expense_and_default_month_selection(client, settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("empty-dashboard@example.com", "pw")
    client.force_login(user)
    response = client.get(reverse("money:dashboard"))
    assert response.status_code == 200 and b"Set opening funds" in response.content
    assert b"<canvas" not in response.content
    set_opening_balance(
        owner=user, amount_minor=0, start_date=date(2026, 1, 1), revision=0, save_token=uuid.uuid4()
    )
    assert b"Plan this month" in client.get(reverse("money:dashboard")).content
    current = date(2026, 11, 1)
    with patch("money.dashboard.timezone.localdate", return_value=date(2026, 11, 27)):
        create_budget(
            owner=user, month=date(2026, 12, 1), planned_limit_minor=None, save_token=uuid.uuid4()
        )
        recent = create_budget(
            owner=user, month=date(2026, 10, 1), planned_limit_minor=None, save_token=uuid.uuid4()
        )
        assert dashboard_summary(user)["summary"]["budget"].pk == recent.pk
        selected = create_budget(
            owner=user, month=current, planned_limit_minor=None, save_token=uuid.uuid4()
        )
        data = dashboard_summary(user)
        assert data["summary"]["budget"].pk == selected.pk and data["chart"] is None
    response = client.get(reverse("money:dashboard"), {"budget": selected.pk})
    assert b"No expenses yet" in response.content and b"<canvas" not in response.content


def test_owner_selection_invalid_query_failure_and_read_only_api(history, client):
    user, january, _, _ = history
    other = get_user_model().objects.create_user("foreign-dashboard@example.com", "pw")
    client.force_login(other)
    assert client.get(reverse("money:dashboard"), {"budget": january.pk}).status_code == 404
    api = APIClient()
    assert api.get("/api/v1/dashboard/").status_code == 403
    api.force_login(user)
    assert api.get("/api/v1/dashboard/", {"budget": "invalid"}).status_code == 422
    assert api.post("/api/v1/dashboard/", {}, format="json").status_code == 405
    response = api.get("/api/v1/dashboard/", {"budget": january.pk})
    assert response.status_code == 200 and response.data["summary"]["available_minor"] == -1
    assert "no-store" in response["Cache-Control"]
    client.force_login(user)
    with patch("money.dashboard.budget_summary", side_effect=OperationalError("private details")):
        response = client.get(reverse("money:dashboard"), {"budget": january.pk})
        api_response = api.get("/api/v1/dashboard/", {"budget": january.pk})
    assert response.status_code == api_response.status_code == 503
    assert b"private details" not in response.content and "private details" not in str(
        api_response.data
    )


def test_query_count_does_not_grow_with_categories_and_chart_is_bounded(history):
    user, january, _, _ = history
    with CaptureQueriesContext(connection) as small:
        dashboard_summary(user, budget_id=january.pk)
    Category.objects.bulk_create(
        [
            Category(
                budget=january,
                name=f"Category {index}",
                normalized_name=f"category {index}",
                planned_minor=index + 1,
                create_token=uuid.uuid4(),
                last_save_token=uuid.uuid4(),
            )
            for index in range(192)
        ]
    )
    with CaptureQueriesContext(connection) as large:
        data = dashboard_summary(user, budget_id=january.pk)
    assert len(large) == len(small)
    assert len(data["summary"]["categories"]) == 200 and len(data["chart"]["labels"]) == 12


def test_picker_is_bounded_and_keeps_old_selected_month(history):
    user, january, _, _ = history
    for year in range(2027, 2030):
        for month in range(1, 13):
            create_budget(
                owner=user,
                month=date(year, month, 1),
                planned_limit_minor=None,
                save_token=uuid.uuid4(),
            )
    data = dashboard_summary(user, budget_id=january.pk)
    assert len(data["periods"]) == 25 and january.pk in [budget.pk for budget in data["periods"]]
