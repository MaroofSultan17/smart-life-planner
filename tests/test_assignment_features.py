import json
import uuid
from datetime import date

import pytest
from currency import format_percent
from django.contrib.auth import get_user_model
from django.urls import reverse
from money.rules import MoneyInputError, savings_basis_points
from money.services import budget_summary, create_budget, save_expense, set_opening_balance
from reports.money import generate_money_report, money_report_source
from reports.pdf import developer_footer
from reports.services import render
from rest_framework.test import APIClient

HOME_KITCHEN = [
    "Grocery",
    "Electricity",
    "Gas",
    "Water",
    "Internet",
    "Rent",
    "Kitchen supplies",
    "Medical expenses",
    "Transportation",
    "Emergency savings",
    "Other",
]


@pytest.mark.parametrize(
    "savings,funds,expected,shown",
    [
        (0, 0, None, "n/a"),
        (5, -10, None, "n/a"),
        (5, 10, 5000, "50.00%"),
        (1, 3, 3333, "33.33%"),
        (2, 3, 6667, "66.67%"),
        (-1, 3, -3333, "-33.33%"),
        (0, 10, 0, "0.00%"),
        (10, 10, 10_000, "100.00%"),
    ],
)
def test_savings_percentage_is_exact_and_rounded_half_up(savings, funds, expected, shown):
    assert savings_basis_points(savings, funds) == expected
    assert format_percent(expected) == shown


@pytest.fixture
def owner(db, settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("assignment@example.com", "pw")
    set_opening_balance(
        owner=user,
        amount_minor=150_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    return user


def _budget(owner, budget_type="general", month=date(2026, 1, 1)):
    return create_budget(
        owner=owner,
        month=month,
        planned_limit_minor=None,
        save_token=uuid.uuid4(),
        budget_type=budget_type,
    )


def test_budget_types_start_with_their_own_categories(owner):
    home = _budget(owner, "home_kitchen")
    personal = _budget(owner, "personal_finance", date(2026, 2, 1))
    general = _budget(owner, month=date(2026, 3, 1))
    assert sorted(home.categories.values_list("name", flat=True)) == sorted(HOME_KITCHEN)
    personal_names = set(personal.categories.values_list("name", flat=True))
    assert {"Fitness and gym", "Investments and savings", "Other"} <= personal_names
    assert "Grocery" not in personal_names
    assert "Housing" in set(general.categories.values_list("name", flat=True))
    with pytest.raises(MoneyInputError):
        _budget(owner, "business", date(2026, 4, 1))


def test_api_creates_typed_budget_and_rejects_unknown_type(owner):
    api = APIClient()
    api.force_authenticate(owner)
    response = api.post(
        reverse("money_api:budget-list"),
        {"month": "2026-01-01", "budget_type": "personal_finance", "save_token": str(uuid.uuid4())},
        format="json",
    )
    assert response.status_code == 201 and response.data["budget_type"] == "personal_finance"
    bad = api.post(
        reverse("money_api:budget-list"),
        {"month": "2026-02-01", "budget_type": "business", "save_token": str(uuid.uuid4())},
        format="json",
    )
    assert bad.status_code in (400, 422)


def test_savings_overspending_and_unplanned_amounts(owner):
    budget = _budget(owner, "home_kitchen")
    rent = budget.categories.get(name="Rent")
    rent.planned_minor = 100_000
    rent.save()
    for amount_minor in (120_000, 40_000):
        budget.refresh_from_db()
        save_expense(
            owner=owner,
            budget_id=budget.pk,
            category_id=rent.pk,
            amount_minor=amount_minor,
            spent_on=date(2026, 1, 5),
            description="",
            revision=budget.revision,
            save_token=uuid.uuid4(),
        )
    summary = budget_summary(owner, budget)
    assert summary["month_funds_minor"] == 150_000
    assert summary["savings_minor"] == -10_000 and summary["overspent_minor"] == 10_000
    assert summary["savings_basis_points"] == -667
    assert summary["unplanned_minor"] == 50_000
    assert summary["overspent_categories"] == ["Rent"]


def test_developer_footer_reads_valid_config_and_skips_bad_ones(tmp_path):
    path = tmp_path / "developer.json"
    assert developer_footer(path) is None  # missing file
    path.write_text("{not json")
    assert developer_footer(path) is None
    good = {"developer_name": "Test Dev", "github_username": "test-dev", "email": "dev@example.com"}
    for broken in [
        dict(good, email="not-an-email"),
        dict(good, github_username="bad name!"),
        dict(good, developer_name="  "),
        {"developer_name": "Only name"},
    ]:
        path.write_text(json.dumps(broken))
        assert developer_footer(path) is None
    path.write_text(json.dumps(good))
    assert developer_footer(path) == "Developed by Test Dev · github.com/test-dev · dev@example.com"


def test_money_pdf_has_savings_type_and_developer_footer_on_every_page(owner, monkeypatch):
    monkeypatch.setattr(
        "reports.pdf.developer_footer", lambda: "Developed by Test Dev · github.com/test-dev"
    )
    budget = _budget(owner, "home_kitchen")
    for index in range(70):  # enough rows for more than one page
        budget.categories.create(
            name=f"Extra {index}",
            normalized_name=f"extra {index}",
            create_token=uuid.uuid4(),
            last_save_token=uuid.uuid4(),
        )
    _, token = money_report_source(owner, budget.pk)
    report, pdf, _ = generate_money_report(owner=owner, budget_id=budget.pk, source_token=token)
    assert b"Page 2 of" in pdf
    assert pdf.count(b"github.com/test-dev") >= 2
    assert b"Monthly Financial Report" in pdf and b"Home & Kitchen" in pdf
    assert b"Savings percentage" in pdf and b"100.00%" in pdf
    old = dict(report.snapshot)
    for key in ("savings_minor", "savings_basis_points", "unplanned_minor", "budget_type"):
        old.pop(key)
    report.snapshot = old
    assert render(report).startswith(b"%PDF")  # reports saved before this change still render
