import uuid
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import OperationalError
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from trips.models import Destination, DestinationRate, Trip
from trips.optimizer import find_alternatives, verdict
from trips.services import estimate_trip


@pytest.fixture(autouse=True)
def clear_request_throttles():
    cache.clear()


def make_rate(name, kind, tier="standard", stay="hotel", **prices):
    destination = Destination.objects.get(name=name)
    destination.destination_type = kind
    destination.save()
    return DestinationRate.objects.create(
        destination=destination,
        departure_city="Islamabad",
        tier=tier,
        transport="bus",
        stay=stay,
        room_capacity=2,
        as_of=timezone.localdate(),
        **prices,
    )


@pytest.fixture
def catalogue(db):
    """Compact catalogue: room step, same-type ranking, a cheaper city and a cheaper tier."""
    return {
        "murree": make_rate(
            "Murree", "Hill station", transport_minor=100, room_minor=200, food_minor=10,
            activities_minor=20, other_minor=30,
        ),
        "nathiagali": make_rate(
            "Nathiagali", "Hill station", transport_minor=50, room_minor=100, food_minor=10,
            activities_minor=10, other_minor=0,
        ),
        "lahore": make_rate(
            "Lahore", "City", transport_minor=10, room_minor=50, food_minor=10,
            activities_minor=0, other_minor=0,
        ),
        "murree_budget": make_rate(
            "Murree", "Hill station", tier="budget", stay="guesthouse", transport_minor=100,
            room_minor=100, food_minor=10, activities_minor=20, other_minor=30,
        ),
    }  # fmt: skip


def inputs(rate, **changes):
    return {
        "destination_id": rate.destination_id,
        "departure_city": "Islamabad",
        "tier": rate.tier,
        "transport": rate.transport,
        "stay": rate.stay,
        "travellers": 5,
        "days": 4,
        "budget_minor": 2100,
        **changes,
    }


def form_data(rate, **changes):
    values = inputs(rate, **changes)
    budget = values.pop("budget_minor")
    values["destination"] = values.pop("destination_id")
    values["budget"] = f"{budget // 100}.{budget % 100:02d}"
    return values


@pytest.mark.parametrize(
    ("total", "budget", "expected"),
    [(100, 100, "exact"), (99, 100, "within"), (101, 100, "over")],
)
def test_verdict_is_exact_to_one_minor_unit(total, budget, expected):
    assert verdict(total, budget) == expected


def test_emergency_buffer_explains_an_over_budget_verdict(catalogue):
    quote = estimate_trip(**inputs(catalogue["murree"], budget_minor=2700))  # subtotal 2630
    result = find_alternatives(quote)
    assert (quote["total_minor"], result["verdict"]) == (2893, "over")
    assert result["emergency_pushes_over"] is True
    assert result["funding"] == {"minimum_budget_minor": 2893, "extra_minor": 193}


def test_alternatives_fit_are_ranked_capped_and_respect_room_steps(catalogue):
    quote = estimate_trip(**inputs(catalogue["murree"]))
    result = find_alternatives(quote)
    picked = [
        (alt["family"], alt["quote"]["destination"].name, alt["quote"]["travellers"],
         alt["quote"]["days"], alt["quote"]["total_minor"])
        for alt in result["alternatives"]
    ]  # fmt: skip
    assert picked == [
        ("other_destination", "Nathiagali", 5, 4, 1540),
        ("cheaper_choice", "Murree", 5, 4, 1903),
        ("shorter_trip", "Murree", 5, 2, 1463),
    ]
    assert all(alt["quote"]["total_minor"] <= 2100 for alt in result["alternatives"])
    assert all(
        alt["remaining_minor"] == 2100 - alt["quote"]["total_minor"]
        for alt in result["alternatives"]
    )
    assert result["alternatives"][1]["changes"] == ["Tier: Budget", "Stay: Guesthouse"]

    # With the two cheaper rates inactive, the fewer-travellers family surfaces:
    # 4 travellers need 2 rooms (2057 fits), so the largest fitting count is 4, not 3.
    DestinationRate.objects.filter(
        pk__in=[catalogue["nathiagali"].pk, catalogue["murree_budget"].pk]
    ).update(active=False)
    families = {alt["family"]: alt["quote"] for alt in find_alternatives(quote)["alternatives"]}
    assert families["fewer_travellers"]["travellers"] == 4
    assert families["fewer_travellers"]["total_minor"] == 2057


def test_nothing_fits_offers_the_cheapest_available_estimate(catalogue):
    quote = estimate_trip(**inputs(catalogue["murree"], budget_minor=1))
    result = find_alternatives(quote)
    assert result["alternatives"] == []
    assert result["cheapest"]["destination"].name == "Lahore"
    assert (result["cheapest"]["travellers"], result["cheapest"]["days"]) == (1, 1)


def test_within_budget_has_no_funding_or_reduction_families(catalogue):
    result = find_alternatives(estimate_trip(**inputs(catalogue["murree"], budget_minor=5000)))
    assert result["verdict"] == "within" and result["funding"] is None
    assert {alt["family"] for alt in result["alternatives"]} <= {
        "other_destination",
        "cheaper_choice",
    }


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("saver@example.com")


@pytest.fixture
def web(client, user):
    client.force_login(user)
    return client


def preview(web, rate, url=None, **changes):
    response = web.post(url or reverse("trips:trip_new"), form_data(rate, **changes))
    assert response.status_code == 200
    quote = response.context["quote"]
    return {
        **form_data(rate, **changes),
        "reviewed_revision": quote["catalogue_revision"],
        "reviewed_total_minor": quote["total_minor"],
        "save_token": str(response.context["save_token"]),
    }


def test_preview_shows_alternatives_chart_and_saves_nothing(web, catalogue):
    response = web.post(reverse("trips:trip_new"), form_data(catalogue["murree"]))
    page = response.content.decode()
    assert "trip-compare-chart" in page and "Use option 1" in page
    assert "Funding suggestion" in page and "Over budget" in page
    assert response.context["compare_data"]["amounts_minor"][:2] == [2100, 2893]
    assert Trip.objects.count() == 0


def test_save_replay_and_snapshot_stay_stable(web, user, catalogue):
    review = preview(web, catalogue["murree"])
    first = web.post(reverse("trips:trip_create"), review)
    again = web.post(reverse("trips:trip_create"), review)
    trip = Trip.objects.get()
    assert first.status_code == again.status_code == 302
    assert first["Location"] == again["Location"] == trip.get_absolute_url()
    assert (trip.owner, trip.estimate_snapshot["total_minor"], trip.revision) == (user, 2893, 1)

    catalogue["murree"].transport_minor = 999
    catalogue["murree"].save()
    detail = web.get(trip.get_absolute_url())
    assert detail.context["quote"]["total_minor"] == 2893
    assert "PKR 28.93" in detail.content.decode()


def test_changed_prices_or_tampered_total_require_review_again(web, catalogue):
    review = preview(web, catalogue["murree"])
    tampered = web.post(reverse("trips:trip_create"), {**review, "reviewed_total_minor": 1})
    assert "estimate changed" in tampered.context["notice"]

    catalogue["murree"].transport_minor = 150
    catalogue["murree"].save()
    changed = web.post(reverse("trips:trip_create"), review)
    assert "estimate changed" in changed.context["notice"]
    assert changed.context["quote"]["total_minor"] != review["reviewed_total_minor"]
    assert Trip.objects.count() == 0

    missing = web.post(reverse("trips:trip_create"), {**review, "save_token": "nope"})
    assert missing.status_code == 422 and Trip.objects.count() == 0


def test_edit_cancel_update_and_stale_revision(web, catalogue):
    web.post(reverse("trips:trip_create"), preview(web, catalogue["murree"]))
    trip = Trip.objects.get()
    edit_url = reverse("trips:trip_edit", args=[trip.pk])
    assert web.get(edit_url).context["form"].initial["travellers"] == 5

    review = preview(web, catalogue["murree"], url=edit_url, travellers=2)
    trip.refresh_from_db()
    assert (trip.travellers, trip.revision) == (5, 1)  # preview / cancel keeps the saved trip

    update_url = reverse("trips:trip_update", args=[trip.pk])
    assert web.post(update_url, {**review, "trip_revision": 1}).status_code == 302
    trip.refresh_from_db()
    assert (trip.travellers, trip.revision) == (2, 2)

    stale = preview(web, catalogue["murree"], url=edit_url, travellers=3)
    response = web.post(update_url, {**stale, "trip_revision": 1})
    assert response["Location"] == trip.get_absolute_url()
    trip.refresh_from_db()
    assert (trip.travellers, trip.revision) == (2, 2)


def test_trips_are_private_to_their_owner(web, client, catalogue):
    web.post(reverse("trips:trip_create"), preview(web, catalogue["murree"]))
    trip = Trip.objects.get()
    assert (
        trip.estimate_snapshot["destination"]["name"]
        in web.get(reverse("trips:trip_list")).content.decode()
    )

    other = get_user_model().objects.create_user("other@example.com")
    client.force_login(other)
    assert client.get(reverse("trips:trip_list")).context["page"].object_list == []
    for url in (trip.get_absolute_url(), reverse("trips:trip_edit", args=[trip.pk])):
        assert client.get(url).status_code == 404
    assert client.post(reverse("trips:trip_update", args=[trip.pk]), {}).status_code == 404


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_login(user)
    return client


def reviewed(api, rate, **changes):
    estimate = api.post("/api/v1/trip-estimates/", inputs(rate, **changes), format="json").json()
    return {
        **inputs(rate, **changes),
        "reviewed_revision": estimate["catalogue_revision"],
        "reviewed_total_minor": estimate["total_minor"],
        "save_token": str(uuid.uuid4()),
    }


def test_api_alternatives_and_search_failure(api, catalogue):
    body = api.post("/api/v1/trip-alternatives/", inputs(catalogue["murree"]), format="json").json()
    assert body["verdict"] == "over" and body["estimate"]["total_minor"] == 2893
    assert [alt["quote"]["total_minor"] for alt in body["alternatives"]] == [1540, 1903, 1463]
    assert body["funding"]["extra_minor"] == 793

    with patch("trips.optimizer.active_rates", side_effect=OperationalError):
        failed = api.post("/api/v1/trip-alternatives/", inputs(catalogue["murree"]), format="json")
    assert failed.status_code == 503 and failed.json()["error"]["code"] == "service_unavailable"


def test_api_save_replay_conflicts_and_updates(api, user, catalogue):
    review = reviewed(api, catalogue["murree"])
    created = api.post("/api/v1/trips/", review, format="json")
    replay = api.post("/api/v1/trips/", review, format="json")
    assert (created.status_code, replay.status_code) == (201, 200)
    assert created.json()["id"] == replay.json()["id"] and Trip.objects.count() == 1
    assert created.json()["verdict"] == "over"

    reused = api.post("/api/v1/trips/", {**review, "travellers": 2}, format="json")
    changed = api.post(
        "/api/v1/trips/", {**review, "reviewed_total_minor": 1, "save_token": str(uuid.uuid4())},
        format="json",
    )  # fmt: skip
    assert reused.status_code == changed.status_code == 409
    assert changed.json()["error"]["code"] == "conflict"

    trip_url = f"/api/v1/trips/{created.json()['id']}/"
    patch_review = reviewed(api, catalogue["murree"], travellers=2)
    keys = ("travellers", "reviewed_revision", "reviewed_total_minor", "save_token")
    changes = {key: patch_review[key] for key in keys}
    patched = api.patch(trip_url, {**changes, "revision": 1}, format="json")
    assert patched.status_code == 200
    assert (patched.json()["revision"], patched.json()["estimate"]["travellers"]) == (2, 2)

    stale = api.put(trip_url, {**reviewed(api, catalogue["murree"]), "revision": 1}, format="json")
    assert stale.status_code == 409

    assert [row["id"] for row in api.get("/api/v1/trips/").json()["results"]] == [
        created.json()["id"]
    ]
    other = APIClient()
    other.force_login(get_user_model().objects.create_user("api-other@example.com"))
    assert other.get(trip_url).status_code == 404
    assert other.get("/api/v1/trips/").json()["results"] == []
