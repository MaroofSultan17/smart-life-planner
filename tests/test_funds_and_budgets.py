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
from money.models import Budget, Category, Income
from money.rules import MoneyConflict, MoneyInputError
from money.services import (
    add_income,
    budget_summary,
    create_budget,
    funds_summary,
    remove_category,
    save_category,
    set_opening_balance,
)
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db


@pytest.fixture
def user(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    return get_user_model().objects.create_user("money@example.com", "Cedar!River-Route-48")


@pytest.fixture
def funds(user):
    return set_opening_balance(
        owner=user,
        amount_minor=2_000_000,
        start_date=date(2026, 1, 15),
        revision=0,
        save_token=uuid.uuid4(),
    )


def receipt(user, funds, amount=5_000_000, received_date=date(2026, 2, 1), token=None):
    funds.refresh_from_db()
    return add_income(
        owner=user,
        amount_minor=amount,
        received_date=received_date,
        source="salary",
        revision=funds.revision,
        save_token=token or uuid.uuid4(),
    )


def month(user, value=date(2026, 2, 1), limit=6_000_000):
    return create_budget(
        owner=user, month=value, planned_limit_minor=limit, save_token=uuid.uuid4()
    )


def test_received_money_carry_and_plans_have_one_exact_source(user, funds):
    receipt(user, funds)
    february = month(user)
    march = month(user, date(2026, 3, 1))
    assert funds_summary(user)["available_minor"] == 7_000_000
    assert budget_summary(user, february)["opening_minor"] == 2_000_000
    assert budget_summary(user, february)["income_minor"] == 5_000_000
    assert budget_summary(user, march)["opening_minor"] == 7_000_000
    save_category(
        owner=user,
        budget_id=february.pk,
        name="Gym",
        planned_minor=7_000_001,
        revision=february.revision,
        save_token=uuid.uuid4(),
    )
    summary = budget_summary(user, february)
    assert summary["over_limit_minor"] == 1_000_001
    assert summary["over_funds_minor"] == 1
    assert funds_summary(user)["available_minor"] == 7_000_000
    assert Income.objects.count() == 1


def test_receipt_replay_fresh_identical_and_stale_revision(user, funds):
    token = uuid.uuid4()
    original_revision = funds.revision
    first = receipt(user, funds, token=token)
    replay = add_income(
        owner=user,
        amount_minor=5_000_000,
        received_date=date(2026, 2, 1),
        source="salary",
        revision=original_revision,
        save_token=token,
    )
    assert replay.pk == first.pk
    with pytest.raises(MoneyConflict):
        add_income(
            owner=user,
            amount_minor=1,
            received_date=date(2026, 2, 1),
            source="salary",
            revision=original_revision,
            save_token=token,
        )
    with pytest.raises(MoneyConflict):
        add_income(
            owner=user,
            amount_minor=5_000_000,
            received_date=date(2026, 2, 1),
            source="salary",
            revision=original_revision,
            save_token=uuid.uuid4(),
        )
    receipt(user, funds)
    assert Income.objects.count() == 2


def test_opening_correction_recalculates_carry_and_preserves_cutoff(user, funds):
    receipt(user, funds)
    budget = month(user)
    funds.refresh_from_db()
    set_opening_balance(
        owner=user,
        amount_minor=0,
        start_date=funds.start_date,
        revision=funds.revision,
        save_token=uuid.uuid4(),
    )
    assert budget_summary(user, budget)["opening_minor"] == 0
    funds.refresh_from_db()
    with pytest.raises(MoneyInputError):
        set_opening_balance(
            owner=user,
            amount_minor=0,
            start_date=date(2026, 1, 14),
            revision=funds.revision,
            save_token=uuid.uuid4(),
        )


@pytest.mark.parametrize("amount", [0, -1, True, 1.5, 1_000_000_001])
def test_invalid_receipts_do_not_write(user, funds, amount):
    with pytest.raises(MoneyInputError):
        receipt(user, funds, amount=amount)
    assert not Income.objects.exists()


def test_dates_period_identity_and_category_names(user, funds):
    with pytest.raises(MoneyInputError):
        receipt(user, funds, received_date=date(2026, 1, 14))
    with pytest.raises(MoneyInputError):
        receipt(user, funds, received_date=date(2100, 1, 1))
    with pytest.raises(MoneyInputError):
        month(user, date(2025, 12, 1))
    with pytest.raises(MoneyInputError):
        month(user, date(2026, 2, 2))
    budget = month(user)
    with pytest.raises(MoneyConflict):
        month(user)
    assert Category.objects.filter(budget=budget).count() == 8
    gym = save_category(
        owner=user,
        budget_id=budget.pk,
        name=" Gym ",
        planned_minor=100,
        revision=budget.revision,
        save_token=uuid.uuid4(),
    )
    budget.refresh_from_db()
    for name in ["gym", " ＧＹＭ ", "!!!", " "]:
        with pytest.raises(MoneyInputError):
            save_category(
                owner=user,
                budget_id=budget.pk,
                name=name,
                planned_minor=0,
                revision=budget.revision,
                save_token=uuid.uuid4(),
            )
    renamed = save_category(
        owner=user,
        budget_id=budget.pk,
        category_id=gym.pk,
        name="Fitness",
        planned_minor=200,
        revision=budget.revision,
        save_token=uuid.uuid4(),
    )
    assert renamed.pk == gym.pk
    budget.refresh_from_db()
    remove_category(owner=user, budget_id=budget.pk, category_id=gym.pk, revision=budget.revision)
    assert not Category.objects.filter(pk=gym.pk).exists()
    other = Category.objects.get(budget=budget, normalized_name="other")
    budget.refresh_from_db()
    with pytest.raises(MoneyInputError):
        remove_category(
            owner=user, budget_id=budget.pk, category_id=other.pk, revision=budget.revision
        )


def test_budget_copy_failure_rolls_back(user, funds):
    with patch("money.services.Category.objects.bulk_create", side_effect=OperationalError("test")):
        with pytest.raises(OperationalError):
            month(user)
    assert not Budget.objects.exists()


def test_html_owner_csrf_empty_states_and_database_failure(client, user, funds):
    budget = month(user)
    other = get_user_model().objects.create_user("other-money@example.com", "pw")
    foreign = Client()
    foreign.force_login(other)
    assert foreign.get(reverse("money:budget_detail", args=[budget.pk])).status_code == 404
    client.force_login(user)
    assert b"PKR 20,000.00" in client.get(reverse("money:funds_detail")).content
    with patch(
        "money.services.OpeningBalance.objects.filter", side_effect=OperationalError("private data")
    ):
        response = client.get(reverse("money:funds_detail"))
    assert response.status_code == 503 and b"private data" not in response.content
    csrf = Client(enforce_csrf_checks=True)
    csrf.force_login(user)
    assert csrf.post(reverse("money:income_create"), {}).status_code == 403
    assert Client().get(reverse("money:funds_detail")).status_code == 302


def test_api_same_rules_ownership_types_replay_and_methods(user, funds):
    api = APIClient()
    assert api.get("/api/v1/funds/").status_code == 403
    api.force_login(user)
    payload = {
        "amount_minor": 1,
        "received_date": "2026-02-01",
        "source": "other",
        "revision": funds.revision,
        "save_token": str(uuid.uuid4()),
        "owner": 999,
        "balance_minor": 999,
    }
    first = api.post("/api/v1/income/", payload, format="json")
    assert first.status_code == 201
    assert api.post("/api/v1/income/", payload, format="json").status_code == 200
    assert api.get("/api/v1/funds/").data["available_minor"] == 2_000_001
    assert (
        api.post("/api/v1/income/", {**payload, "amount_minor": True}, format="json").status_code
        == 422
    )
    assert api.delete("/api/v1/funds/").status_code == 405
    csrf = APIClient(enforce_csrf_checks=True)
    csrf.force_login(user)
    assert csrf.post("/api/v1/income/", payload, format="json").status_code == 403


def test_api_budget_category_lifecycle_and_foreign_parent_checks(user, funds):
    from django.core.cache import cache

    cache.clear()
    api = APIClient()
    api.force_login(user)
    payload = {"month": "2026-02-01", "planned_limit_minor": 100, "save_token": str(uuid.uuid4())}
    created = api.post("/api/v1/budgets/", payload, format="json")
    assert created.status_code == 201
    assert api.post("/api/v1/budgets/", payload, format="json").status_code == 200
    url = f"/api/v1/budgets/{created.data['id']}/"
    detail = api.get(url)
    assert len(detail.data["categories"]) == 8
    assert detail.data["opening_minor"] == 2_000_000
    category_payload = {
        "name": "Gym",
        "planned_minor": 101,
        "revision": 1,
        "save_token": str(uuid.uuid4()),
    }
    added = api.post(url + "categories/", category_payload, format="json")
    assert added.status_code == 201
    category_url = url + f"categories/{added.data['id']}/"
    assert api.post(url + "categories/", category_payload, format="json").status_code == 200
    changed = api.patch(
        category_url,
        {"planned_minor": 102, "revision": 2, "save_token": str(uuid.uuid4())},
        format="json",
    )
    assert changed.status_code == 200 and changed.data["name"] == "Gym"
    assert api.get(url).data["over_limit_minor"] == 2
    assert (
        api.put(
            category_url,
            {"planned_minor": 1, "revision": 3, "save_token": str(uuid.uuid4())},
            format="json",
        ).status_code
        == 422
    )
    assert api.delete(category_url, {"revision": 2}, format="json").status_code == 409
    assert api.delete(category_url, {"revision": 3}, format="json").status_code == 204
    assert api.get(category_url).status_code == 404
    assert (
        api.put(
            url,
            {"planned_limit_minor": None, "revision": 4, "save_token": str(uuid.uuid4())},
            format="json",
        ).status_code
        == 200
    )
    other = get_user_model().objects.create_user("foreign-budget@example.com", "pw")
    api.force_login(other)
    assert api.get(url).status_code == 404
    assert api.post(url + "categories/", category_payload, format="json").status_code == 404


def test_opening_api_empty_zero_and_stale_correction(user):
    api = APIClient()
    api.force_login(user)
    empty = api.get("/api/v1/funds/")
    assert empty.status_code == 200 and empty.data["available_minor"] is None
    data = {
        "amount_minor": 0,
        "start_date": "2026-01-01",
        "revision": 0,
        "save_token": str(uuid.uuid4()),
    }
    assert api.put("/api/v1/funds/opening-balance/", data, format="json").status_code == 201
    assert api.get("/api/v1/funds/").data["available_minor"] == 0
    assert api.put("/api/v1/funds/opening-balance/", data, format="json").status_code == 200
    assert (
        api.put(
            "/api/v1/funds/opening-balance/",
            {**data, "save_token": str(uuid.uuid4())},
            format="json",
        ).status_code
        == 409
    )


def test_unsupported_api_method_does_not_run_write_throttle(user):
    api = APIClient()
    api.force_login(user)
    with patch(
        "money.api_views.ScopedRateThrottle.allow_request",
        side_effect=AssertionError("Unexpected throttle"),
    ):
        response = api.delete("/api/v1/funds/")
    assert response.status_code == 405 and "GET" in response["Allow"]


def test_default_changes_do_not_rewrite_plans_other_protection_and_query_count(user, funds):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from money.models import CategoryTemplate

    budget = month(user)
    CategoryTemplate.objects.filter(normalized_name="food").update(
        name="Meals", normalized_name="meals"
    )
    assert Category.objects.filter(budget=budget, name="Food").exists()
    other = Category.objects.get(budget=budget, normalized_name="other")
    with pytest.raises(MoneyInputError):
        save_category(
            owner=user,
            budget_id=budget.pk,
            category_id=other.pk,
            name="New name",
            planned_minor=0,
            revision=1,
            save_token=uuid.uuid4(),
        )
    with CaptureQueriesContext(connection) as small:
        budget_summary(user, budget)
    Category.objects.bulk_create(
        [
            Category(
                budget=budget,
                name=f"Extra {index}",
                normalized_name=f"extra {index}",
                create_token=uuid.uuid4(),
                last_save_token=uuid.uuid4(),
            )
            for index in range(192)
        ]
    )
    with CaptureQueriesContext(connection) as large:
        assert len(budget_summary(user, budget)["categories"]) == 200
    assert len(large) == len(small)
    with pytest.raises(MoneyInputError):
        save_category(
            owner=user,
            budget_id=budget.pk,
            name="Overflow",
            planned_minor=0,
            revision=1,
            save_token=uuid.uuid4(),
        )


def test_failed_html_save_preserves_input_and_never_claims_success(client, user, funds):
    client.force_login(user)
    with patch("money.services.add_income", side_effect=OperationalError("private data")):
        response = client.post(
            reverse("money:income_create"),
            {
                "amount_minor": "123.45",
                "received_date": "2026-02-01",
                "source": "freelance",
                "revision": funds.revision,
                "save_token": str(uuid.uuid4()),
            },
        )
    assert response.status_code == 503
    assert b'value="123.45"' in response.content
    assert b"private data" not in response.content
    assert not Income.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_concurrent_receipt_same_token_counts_once(user, funds):
    barrier = Barrier(2)
    token = uuid.uuid4()

    def submit(_):
        close_old_connections()
        try:
            barrier.wait(timeout=15)
            return add_income(
                owner=user,
                amount_minor=100,
                received_date=date(2026, 2, 1),
                source="other",
                revision=1,
                save_token=token,
            ).pk
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len(set(pool.map(submit, range(2)))) == 1
    assert Income.objects.count() == 1
