import uuid
from datetime import date
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.http import Http404
from django.urls import reverse
from money.allocation import allocation_preview, calculate_allocation
from money.models import Category, Income
from money.rules import MoneyConflict, MoneyInputError
from money.services import create_budget, set_opening_balance


@pytest.mark.parametrize(
    "base,percentages,expected",
    [
        (15_000_000, (5000, 3000, 2000), (7_500_000, 4_500_000, 3_000_000)),
        (15_000_000, (7000, 2000, 1000), (10_500_000, 3_000_000, 1_500_000)),
        (101, (5000, 3000, 2000), (50, 30, 21)),
        (101, (5000, 3000, 1500), (50, 30, 15)),
    ],
)
def test_group_targets_conserve_minor_units(base, percentages, expected):
    result = calculate_allocation(
        base,
        "groups",
        dict(zip(("needs", "wants", "savings"), percentages)),
        [{"category_id": 1, "planned_minor": 0, "group": "needs"}],
    )
    assert tuple(row["target_minor"] for row in result["groups"]) == expected
    assert result["unallocated_minor"] == base


def test_invalid_and_user_entered_allocations():
    percentages = {"needs": 5000, "wants": 3000, "savings": 2000}
    rows = [
        {"category_id": 1, "planned_minor": 50_000, "group": "needs"},
        {"category_id": 2, "planned_minor": 20_000, "group": "needs"},
    ]
    result = calculate_allocation(150_000, "groups", percentages, rows)
    assert result["groups"][0]["unallocated_minor"] == 5000
    for invalid in [dict(percentages, needs=6000), dict(percentages, needs=-1)]:
        with pytest.raises(MoneyInputError):
            calculate_allocation(150_000, "groups", invalid, rows)
    with pytest.raises(MoneyInputError):
        calculate_allocation(100, "direct", {}, [{"category_id": 1, "planned_minor": 101}])


@pytest.mark.django_db
def test_preview_apply_stale_ownership_replay_and_rollback(settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("allocation@example.com", "pw")
    set_opening_balance(
        owner=user,
        amount_minor=150_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    budget = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    rows = [{"category_id": cat.pk, "planned_minor": 100} for cat in budget.categories.all()]
    values = dict(
        owner=user,
        budget_id=budget.pk,
        base_minor=150_000,
        mode="direct",
        percentages={},
        categories=rows,
        revision=1,
        funds_revision=1,
        save_token=uuid.uuid4(),
    )
    allocation_preview(**values)
    assert not budget.categories.filter(planned_minor=100).exists()
    original = Category.save

    def fail(category, *args, **kwargs):
        if category.pk == rows[-1]["category_id"]:
            raise RuntimeError("injected failure")
        return original(category, *args, **kwargs)

    with patch.object(Category, "save", fail), pytest.raises(RuntimeError):
        allocation_preview(**values, apply=True)
    assert not budget.categories.filter(planned_minor=100).exists()
    allocation_preview(**values, apply=True)
    allocation_preview(**values, apply=True)
    budget.refresh_from_db()
    assert budget.revision == 2 and budget.categories.filter(planned_minor=100).count() == len(rows)
    assert not Income.objects.filter(funds__owner=user).exists()
    with pytest.raises(MoneyConflict):
        allocation_preview(**dict(values, save_token=uuid.uuid4()), apply=True)
    with pytest.raises(Http404):
        allocation_preview(
            **dict(values, categories=[*rows[:-1], dict(rows[-1], category_id=999999)])
        )


@pytest.mark.django_db
def test_allocation_page_accepts_preview_for_maximum_categories(client, settings):
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
    user = get_user_model().objects.create_user("allocation-page@example.com", "pw")
    set_opening_balance(
        owner=user,
        amount_minor=150_000,
        start_date=date(2026, 1, 1),
        revision=0,
        save_token=uuid.uuid4(),
    )
    budget = create_budget(
        owner=user, month=date(2026, 1, 1), planned_limit_minor=None, save_token=uuid.uuid4()
    )
    Category.objects.bulk_create(
        Category(
            budget=budget,
            name=f"Extra {index}",
            normalized_name=f"extra {index}",
            create_token=uuid.uuid4(),
            last_save_token=uuid.uuid4(),
        )
        for index in range(200 - budget.categories.count())
    )
    client.force_login(user)
    url = reverse("money:allocation_plan", args=[budget.pk])
    page = client.get(url)
    form = page.context["form"]
    data = {
        "base_minor": "1.00",
        "method": "direct",
        "revision": form.initial["revision"],
        "funds_revision": form.initial["funds_revision"],
        "save_token": form.initial["save_token"],
        "categories-TOTAL_FORMS": 200,
        "categories-INITIAL_FORMS": 200,
        "categories-MIN_NUM_FORMS": 0,
        "categories-MAX_NUM_FORMS": 200,
    }
    for index, category in enumerate(budget.categories.order_by("pk")):
        data[f"categories-{index}-category_id"] = category.pk
        data[f"categories-{index}-planned_minor"] = "0.01" if index == 0 else "0.00"
        data[f"categories-{index}-group"] = ""
    response = client.post(url, data)
    assert response.status_code == 200
    assert response.context["preview"]["allocated_minor"] == 1
