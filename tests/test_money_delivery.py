import uuid
from datetime import date
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.urls import reverse
from money.models import Category, OpeningBalance
from money.rules import MoneyConflict
from money.services import (
    add_income,
    add_refund,
    budget_summary,
    create_budget,
    funds_summary,
    save_expense,
    set_opening_balance,
)
from reports.models import Report
from reports.money import generate_money_report, money_report_source
from reports.services import ReportFailed, render
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def money_history(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("delivery@example.com", "pw")
    set_opening_balance(
        owner=user,
        amount_minor=150_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    january = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    february = create_budget(
        owner=user, month=date(2026, 2, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    expense = save_expense(
        owner=user,
        budget_id=january.pk,
        category_id=january.categories.first().pk,
        amount_minor=101,
        spent_on=date(2026, 1, 5),
        description="Purchase",
        revision=1,
        save_token=uuid.uuid4(),
    )
    add_refund(
        owner=user,
        expense_id=expense.pk,
        amount_minor=51,
        received_date=date(2026, 2, 5),
        revision=1,
        save_token=uuid.uuid4(),
    )
    return user, january, february, expense


@pytest.mark.parametrize("currency", ["USD", "EUR", "GBP", "AED", "SAR"])
def test_preference_future_records_keep_currencies_and_histories_separate(
    money_history, currency, client
):
    user, january, _, _ = money_history
    client.force_login(user)
    assert (
        client.post(
            reverse("accounts:settings"), {"preferred_currency": currency, "owner": 999}
        ).status_code
        == 302
    )
    user.refresh_from_db()
    assert user.preferred_currency == currency
    set_opening_balance(
        owner=user,
        amount_minor=1000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    add_income(
        owner=user,
        amount_minor=200,
        received_date=date(2026, 1, 2),
        source="other",
        revision=1,
        save_token=uuid.uuid4(),
    )
    budget = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    assert budget.currency == currency
    expense = save_expense(
        owner=user,
        budget_id=budget.pk,
        category_id=budget.categories.first().pk,
        amount_minor=100,
        spent_on=date(2026, 1, 5),
        description="",
        revision=1,
        save_token=uuid.uuid4(),
    )
    user.preferred_currency = "PKR"
    user.save()
    add_refund(
        owner=user,
        expense_id=expense.pk,
        amount_minor=25,
        received_date=date(2026, 1, 6),
        revision=1,
        save_token=uuid.uuid4(),
    )
    assert funds_summary(user, currency=currency)["available_minor"] == 1125
    assert budget_summary(user, january)["available_minor"] == 149899
    assert budget_summary(user, budget)["available_minor"] == 1125
    response = client.get(reverse("money:expense_create", args=[budget.pk]))
    assert response.status_code == 200 and f"Spent amount ({currency})".encode() in response.content
    source, token = money_report_source(user, budget.pk)
    report, pdf, _ = generate_money_report(owner=user, budget_id=budget.pk, source_token=token)
    assert source["currency"] == report.currency == currency and f"{currency} 11.25".encode() in pdf
    assert client.get(reverse("money:funds_detail"), {"currency": currency}).status_code == 200


def test_invalid_preference_and_failed_save_preserve_previous_account(money_history, client):
    user, _, _, _ = money_history
    other = get_user_model().objects.create_user(
        "other-preference@example.com", preferred_currency="AED"
    )
    client.force_login(user)
    for value in ["", "XXX"]:
        assert (
            client.post(reverse("accounts:settings"), {"preferred_currency": value}).status_code
            == 422
        )
    with patch(
        "accounts.views.User.objects.filter", side_effect=OperationalError("private details")
    ):
        response = client.post(reverse("accounts:settings"), {"preferred_currency": "USD"})
    assert response.status_code == 503 and b"private details" not in response.content
    user.refresh_from_db()
    other.refresh_from_db()
    assert user.preferred_currency == "PKR" and other.preferred_currency == "AED"


def test_money_report_history_stale_carry_refund_and_safe_render_failure(money_history, client):
    user, january, february, _ = money_history
    source, token = money_report_source(user, february.pk)
    assert source["opening_minor"] == 149899 and source["available_minor"] == 149950
    assert source["prior_category_refunds"][0]["net_minor"] == -51
    with (
        patch(
            "reports.services.render_money_report", side_effect=RuntimeError("private internals")
        ),
        pytest.raises(ReportFailed),
    ):
        generate_money_report(owner=user, budget_id=february.pk, source_token=token)
    assert not Report.objects.exists()
    report, pdf, created = generate_money_report(
        owner=user, budget_id=february.pk, source_token=token
    )
    assert created and b"PKR 1,499.50" in pdf and b"Monthly Financial Report" in pdf
    same, _, created = generate_money_report(owner=user, budget_id=february.pk, source_token=token)
    assert same.pk == report.pk and not created
    funds = OpeningBalance.objects.get(owner=user, currency="PKR")
    add_income(
        owner=user,
        amount_minor=100,
        received_date=date(2026, 1, 2),
        source="other",
        revision=funds.revision,
        save_token=uuid.uuid4(),
    )
    with pytest.raises(MoneyConflict):
        generate_money_report(owner=user, budget_id=february.pk, source_token=token)
    _, new_token = money_report_source(user, february.pk)
    new, new_pdf, _ = generate_money_report(
        owner=user, budget_id=february.pk, source_token=new_token
    )
    assert new.pk != report.pk and b"PKR 1,500.50" in new_pdf
    report.refresh_from_db()
    assert report.snapshot["available_minor"] == 149950 and b"PKR 1,499.50" in render(report)
    client.force_login(user)
    response = client.get(reverse("reports:report_list"))
    assert b"Money report" in response.content and b"February" not in response.content
    assert client.get(reverse("reports:budget_generate", args=[january.pk])).status_code == 405


def test_money_report_multi_page_and_mid_render_source_change(money_history):
    user, january, _, _ = money_history
    Category.objects.bulk_create(
        [
            Category(
                budget=january,
                name=f"Long category <text> {index}",
                normalized_name=f"long {index}",
                planned_minor=1,
                create_token=uuid.uuid4(),
                last_save_token=uuid.uuid4(),
            )
            for index in range(100)
        ]
    )
    _, token = money_report_source(user, january.pk)
    original = render

    def changed(report):
        result = original(report)
        OpeningBalance.objects.filter(owner=user).update(revision=99)
        return result

    with patch("reports.money.render", side_effect=changed), pytest.raises(MoneyConflict):
        generate_money_report(owner=user, budget_id=january.pk, source_token=token)
    assert not Report.objects.exists()
    _, token = money_report_source(user, january.pk)
    _, pdf, _ = generate_money_report(owner=user, budget_id=january.pk, source_token=token)
    drawn = pdf.replace(b") Tj (", b"")  # ReportLab splits literal "<" text into pieces
    assert b"Page 2 of" in pdf and b"Long category <text>" in drawn


def test_money_report_api_owner_csrf_and_source_validation(money_history, client):
    user, january, _, _ = money_history
    api = APIClient()
    preview = f"/api/v1/reports/budgets/{january.pk}/"
    assert api.get(preview).status_code == 403
    api.force_login(user)
    token = api.get(preview).data["source_token"]
    assert api.post("/api/v1/reports/", {"budget_id": january.pk}, format="json").status_code == 422
    payload = {"budget_id": january.pk, "source_token": token, "available_minor": 999}
    result = api.post("/api/v1/reports/", payload, format="json")
    assert (
        result.status_code == 201
        and api.post("/api/v1/reports/", payload, format="json").status_code == 200
    )
    report = Report.objects.get(pk=result.data["id"])
    assert report.snapshot["available_minor"] == 149899
    other = get_user_model().objects.create_user("private-report@example.com")
    api.force_login(other)
    assert api.get(preview).status_code == 404
    assert api.post("/api/v1/reports/", payload, format="json").status_code == 404
    client.force_login(other)
    assert client.get(reverse("reports:budget_preview", args=[january.pk])).status_code == 404
    assert client.get(report.get_download_url()).status_code == 404
    secure = APIClient(enforce_csrf_checks=True)
    secure.force_login(user)
    assert secure.post("/api/v1/reports/", payload, format="json").status_code == 403
