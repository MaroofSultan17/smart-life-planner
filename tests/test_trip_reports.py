import uuid
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from reports.models import Report
from rest_framework.test import APIClient
from trips.models import Destination, DestinationRate, Trip
from trips.services import estimate_trip, save_trip


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user("reporter@example.com")


@pytest.fixture
def rate(db):
    destination = Destination.objects.get(name="Murree")
    destination.name = "Murree <b>&</b> Hills"  # admin text must stay text in the PDF
    destination.save()
    return DestinationRate.objects.create(
        destination=destination, departure_city="Islamabad", tier="standard", transport="bus",
        stay="hotel", transport_minor=100, room_minor=200, room_capacity=2, food_minor=10,
        activities_minor=20, other_minor=30, as_of=timezone.localdate(),
    )  # fmt: skip


def saved_trip(user, rate, trip=None, **changes):
    values = {
        "destination_id": rate.destination_id, "departure_city": "Islamabad", "tier": "standard",
        "transport": "bus", "stay": "hotel", "travellers": 5, "days": 4, "budget_minor": 2100,
        **changes,
    }  # fmt: skip
    return save_trip(
        owner=user, quote=estimate_trip(**values), save_token=uuid.uuid4(), trip=trip,
        expected_revision=trip.revision if trip else None,
    )  # fmt: skip


@pytest.fixture
def web(client, user):
    client.force_login(user)
    return client


def test_download_pdf_reuses_the_revision_report(web, user, rate):
    trip = saved_trip(user, rate)
    url = reverse("reports:trip_generate", args=[trip.pk])
    first, second = web.post(url), web.post(url)
    assert first.status_code == second.status_code == 200
    assert first["Content-Type"] == "application/pdf"
    assert first["Content-Disposition"].startswith('attachment; filename="estimated-trip-plan-')
    pdf = first.content
    assert pdf.startswith(b"%PDF")
    for text in (
        b"ESTIMATED TRIP PLAN",
        b"PKR 28.93",
        b"Over budget",
        b"Shortage PKR 7.93",
        b"Page 1 of ",
    ):
        assert text in pdf
    # Admin text is drawn literally: tags are not applied and not double-escaped.
    drawn = pdf.replace(b") Tj (", b"")  # ReportLab splits literal "<" text into pieces
    assert b"(Murree <b>&</b> Hills from Islamabad) Tj" in drawn and b"&lt;" not in pdf
    assert Report.objects.count() == 1


def test_new_revision_gets_a_new_report_and_old_one_stays(web, user, rate):
    trip = saved_trip(user, rate)
    web.post(reverse("reports:trip_generate", args=[trip.pk]))
    old = Report.objects.get()
    saved_trip(user, rate, trip=trip, travellers=2)
    web.post(reverse("reports:trip_generate", args=[trip.pk]))
    assert Report.objects.count() == 2
    old_pdf = web.get(old.get_download_url())
    assert old_pdf.status_code == 200 and b"PKR 28.93" in old_pdf.content
    assert [r.source_revision for r in Report.objects.order_by("generated_at")] == [1, 2]
    preview = web.get(reverse("reports:trip_preview", args=[trip.pk])).content.decode()
    assert "older version" in preview and "Download PDF again" in preview


def test_long_trip_is_multi_page_with_numbers(web, user, rate):
    trip = saved_trip(user, rate, days=30, budget_minor=1_000_000)
    pdf = web.post(reverse("reports:trip_generate", args=[trip.pk])).content
    assert b"Page 2 of" in pdf and b"Day 30" in pdf


def test_render_failure_records_nothing(web, user, rate):
    trip = saved_trip(user, rate)
    with patch("reports.services.render_trip_report", side_effect=RuntimeError("font")):
        response = web.post(reverse("reports:trip_generate", args=[trip.pk]))
    assert response.status_code == 503 and "could not be created" in response.content.decode()
    assert Report.objects.count() == 0


def test_reports_are_private(web, client, user, rate):
    trip = saved_trip(user, rate)
    web.post(reverse("reports:trip_generate", args=[trip.pk]))
    report = Report.objects.get()
    other = get_user_model().objects.create_user("peek@example.com")
    client.force_login(other)
    assert client.get(report.get_download_url()).status_code == 404
    assert client.get(reverse("reports:trip_preview", args=[trip.pk])).status_code == 404
    assert client.post(reverse("reports:trip_generate", args=[trip.pk])).status_code == 404
    assert list(client.get(reverse("reports:report_list")).context["page"].object_list) == []
    assert client.get(reverse("reports:trip_generate", args=[trip.pk])).status_code == 405


def test_report_api_create_reuse_download_and_privacy(user, rate):
    trip = saved_trip(user, rate)
    api = APIClient()
    api.force_login(user)
    created = api.post("/api/v1/reports/", {"trip_id": trip.pk}, format="json")
    reused = api.post("/api/v1/reports/", {"trip_id": trip.pk}, format="json")
    assert (created.status_code, reused.status_code) == (201, 200)
    assert created.json()["id"] == reused.json()["id"] and created.json()["source_revision"] == 1
    download = api.get(created.json()["download_url"])
    assert download.status_code == 200 and download.content.startswith(b"%PDF")
    assert [row["id"] for row in api.get("/api/v1/reports/").json()["results"]] == [
        created.json()["id"]
    ]

    other = APIClient()
    other.force_login(get_user_model().objects.create_user("api-peek@example.com"))
    assert other.post("/api/v1/reports/", {"trip_id": trip.pk}, format="json").status_code == 404
    assert other.get(created.json()["download_url"]).status_code == 404
    assert Trip.objects.count() == 1
