from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import IntegrityError, OperationalError, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from trips.admin import DestinationRateForm
from trips.models import Destination, DestinationRate


@pytest.fixture(autouse=True)
def clear_request_throttles():
    cache.clear()


@pytest.fixture
def rate(db):
    return DestinationRate.objects.create(
        destination=Destination.objects.get(name="Murree"),
        departure_city="Islamabad",
        tier="standard",
        transport="bus",
        stay="hotel",
        transport_minor=100,
        room_minor=200,
        room_capacity=2,
        food_minor=10,
        activities_minor=20,
        other_minor=30,
        as_of=timezone.localdate(),
    )


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("trip@example.com")


@pytest.fixture
def api(user):
    client = APIClient()
    client.force_login(user)

    return client


def payload(rate, **changes):
    values = {
        "destination_id": rate.destination_id,
        "departure_city": "Islamabad",
        "tier": "standard",
        "transport": "bus",
        "stay": "hotel",
        "travellers": 5,
        "days": 4,
        "budget_minor": 10000,
        "currency": "PKR",
    }
    values.update(changes)

    return values


def test_api_web_and_chart_share_the_approved_calculation(api, rate):
    response = api.post(
        reverse("api_v1:trip-estimate"),
        payload(rate, total_minor=1, owner_id=999, transport_minor=1),
        format="json",
    )
    assert response.status_code == 200
    assert response.json()["total_minor"] == 2893
    assert response.json()["catalogue_revision"] and response.json()["as_of"]
    before_revision = rate.revision
    html = api.post(
        reverse("trips:trip_new"),
        {
            "destination": rate.destination_id,
            "departure_city": "Islamabad",
            "tier": "standard",
            "transport": "bus",
            "stay": "hotel",
            "travellers": "5",
            "days": "4",
            "budget": "100.00",
            "total_minor": "1",
        },
    )
    assert html.status_code == 200
    assert html.context["quote"]["total_minor"] == response.json()["total_minor"]
    assert html.context["chart_data"]["amounts_minor"] == [500, 1800, 200, 100, 30, 263]
    assert b"PKR 28.93" in html.content and b"PKR 5.79" in html.content
    assert b"Unsaved" in html.content or b"unsaved" in html.content
    rate.refresh_from_db()
    assert rate.revision == before_revision and rate.transport_minor == 100
    assert DestinationRate.objects.count() == 1


@pytest.mark.parametrize(
    "change",
    [
        {"travellers": 0},
        {"travellers": 51},
        {"days": 31},
        {"days": 1.0},
        {"days": True},
        {"days": "4"},
        {"nights": 4},
        {"budget_minor": 0},
        {"budget_minor": 1000000001},
        {"budget_minor": 100.5},
        {"currency": "USD"},
        {"departure_city": "Uncovered city"},
        {"destination_id": 999999},
        {"tier": "unknown"},
    ],
)
def test_api_rejects_bad_inputs_with_the_shared_error_contract(api, rate, change):
    response = api.post(reverse("api_v1:trip-estimate"), payload(rate, **change), format="json")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["fields"]


def test_zero_night_quote_does_not_need_overnight_prices(api, rate):
    rate.room_minor = rate.room_capacity = None
    rate.save()
    day_trip = api.post(reverse("api_v1:trip-estimate"), payload(rate, days=1), format="json")
    assert day_trip.status_code == 200
    assert day_trip.json()["lines"][1]["amount_minor"] == 0
    overnight = api.post(reverse("api_v1:trip-estimate"), payload(rate), format="json")
    assert overnight.status_code == 503
    assert overnight.json()["error"]["code"] == "service_unavailable"
    assert "total_minor" not in overnight.json()


def test_catalogue_lists_coverage_and_respects_active_flags(api, rate):
    response = api.get(reverse("api_v1:destination-list"))
    assert response.status_code == 200 and response.json()["count"] == 9
    murree = next(item for item in response.json()["results"] if item["id"] == rate.destination_id)
    assert murree["available_profiles"][0]["departure_city"] == "Islamabad"
    rate.destination.active = False
    rate.destination.save()
    assert api.get(reverse("api_v1:destination-list")).json()["count"] == 8
    assert (
        api.post(reverse("api_v1:trip-estimate"), payload(rate), format="json").status_code == 422
    )


def test_catalogue_is_paginated(api, db):
    Destination.objects.bulk_create(
        [Destination(name=f"Test place {index}") for index in range(20)]
    )
    response = api.get(reverse("api_v1:destination-list"))
    assert response.json()["count"] == 29
    assert len(response.json()["results"]) == 25
    assert len(api.get(response.json()["next"]).json()["results"]) == 4


def test_empty_catalogue_is_explicit_and_does_not_invent_prices(api):
    response = api.get(reverse("trips:trip_new"))
    assert response.status_code == 200
    assert b"Route prices have not been configured" in response.content
    assert b"disabled data-unavailable" in response.content
    assert b'option value="budget"' in response.content
    assert b'option value="bus"' in response.content
    assert b'option value="hotel"' in response.content
    assert response.context["quote"] is None


def test_oversized_catalogue_is_explicit_instead_of_silently_truncated(api, rate):
    DestinationRate.objects.bulk_create(
        [
            DestinationRate(
                destination=rate.destination,
                departure_city=f"Covered city {index}",
                tier="standard",
                transport="bus",
                stay="hotel",
                transport_minor=100,
                food_minor=10,
                activities_minor=20,
                other_minor=30,
                as_of=timezone.localdate(),
            )
            for index in range(500)
        ]
    )
    response = api.get(reverse("api_v1:destination-list"))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


def test_failed_catalogue_reads_are_not_empty_or_zero_quotes(api, rate, caplog):
    with patch(
        "trips.services.active_rates", side_effect=OperationalError("private operation marker")
    ):
        for url in (reverse("api_v1:destination-list"), reverse("trips:trip_new")):
            response = api.get(url)
            assert response.status_code == 503
            assert b"private operation marker" not in response.content
        response = api.post(reverse("api_v1:trip-estimate"), payload(rate), format="json")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "service_unavailable"
    assert "private operation marker" not in caplog.text


def test_anonymous_csrf_method_and_parser_boundaries(rate, user):
    client = APIClient(enforce_csrf_checks=True)
    url = reverse("api_v1:trip-estimate")
    assert client.post(url, payload(rate), format="json").status_code == 403
    assert client.get(reverse("trips:trip_new")).status_code == 302
    client.force_login(user)
    assert client.post(url, payload(rate), format="json").status_code == 403
    client.cookies["csrftoken"] = "a" * 32
    response = client.post(url, payload(rate), format="json", HTTP_X_CSRFTOKEN="a" * 32)
    assert response.status_code == 200
    wrong_method = client.get(url)
    assert wrong_method.status_code == 405 and "POST" in wrong_method["Allow"]
    malformed = client.post(url, "{", content_type="application/json", HTTP_X_CSRFTOKEN="a" * 32)
    assert malformed.status_code == 400
    wrong_type = client.post(url, "plain", content_type="text/plain", HTTP_X_CSRFTOKEN="a" * 32)
    assert wrong_type.status_code == 415


def test_estimate_throttle_has_retry_header(api, rate):
    for _ in range(30):
        assert (
            api.post(reverse("api_v1:trip-estimate"), payload(rate), format="json").status_code
            == 200
        )
    response = api.post(reverse("api_v1:trip-estimate"), payload(rate), format="json")
    assert response.status_code == 429 and int(response["Retry-After"]) > 0
    assert response.json()["error"]["code"] == "rate_limited"


@pytest.mark.parametrize(
    "change",
    [
        {"food_minor": -1},
        {"room_minor": 1000000001},
        {"room_minor": None},
        {"room_capacity": None},
        {"currency": "USD"},
    ],
)
def test_database_rejects_invalid_catalogue_values(rate, change):
    with pytest.raises(IntegrityError), transaction.atomic():
        DestinationRate.objects.filter(pk=rate.pk).update(**change)


def test_catalogue_uniqueness_and_decimal_admin_entry(rate, api, user):
    values = {
        "destination": rate.destination_id,
        "departure_city": "New city",
        "tier": "standard",
        "transport": "bus",
        "stay": "hotel",
        "currency": "PKR",
        "transport_minor": "100.50",
        "room_minor": "200.25",
        "room_capacity": 2,
        "food_minor": "0.30",
        "activities_minor": "20",
        "other_minor": "30.00",
        "as_of": timezone.localdate().isoformat(),
        "active": True,
    }
    form = DestinationRateForm(data=values)
    assert form.is_valid(), form.errors
    saved = form.save()
    saved.refresh_from_db()
    assert saved.transport_minor == 10050 and saved.room_minor == 20025
    assert saved.food_minor == 30
    before = saved.revision
    saved.food_minor = 123
    saved.save()
    assert saved.revision > before
    form = DestinationRateForm(data={**values, "departure_city": "Another", "food_minor": "0.001"})
    assert not form.is_valid() and "food_minor" in form.errors
    with pytest.raises(IntegrityError), transaction.atomic():
        DestinationRate.objects.create(
            **{
                name: getattr(rate, name)
                for name in (
                    "destination",
                    "tier",
                    "transport",
                    "stay",
                    "currency",
                    "transport_minor",
                    "room_minor",
                    "room_capacity",
                    "food_minor",
                    "activities_minor",
                    "other_minor",
                    "as_of",
                )
            },
            departure_city="ISLAMABAD",
        )
    url = reverse("admin:trips_destinationrate_add")
    assert api.get(url).status_code == 302
    user.is_staff = True
    user.save()
    assert api.get(url).status_code == 403
    user.user_permissions.add(
        Permission.objects.get(content_type__app_label="trips", codename="add_destinationrate")
    )
    assert api.get(url).status_code == 200


def test_admin_prices_are_escaped_in_the_quote(api, rate):
    rate.destination.name = "</script><script>alert(1)</script>"
    rate.destination.save()
    response = api.post(
        reverse("trips:trip_new"),
        {
            "destination": rate.destination_id,
            "departure_city": "Islamabad",
            "tier": "standard",
            "transport": "bus",
            "stay": "hotel",
            "travellers": "1",
            "days": "1",
            "budget": "100.00",
        },
    )
    assert response.status_code == 200
    assert b"<script>alert(1)</script>" not in response.content
    assert b"&lt;script&gt;" in response.content
