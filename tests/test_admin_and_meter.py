from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from trips.models import DestinationRate
from trips.templatetags.trip_money import budget_meter


def test_budget_meter_geometry():
    assert budget_meter(50, 100) == {"fill": 0.5, "marker": None, "over": False}
    assert budget_meter(100, 100)["over"] is False
    assert budget_meter(200, 100) == {"fill": 1, "marker": 50.0, "over": True}


def test_admin_dashboard_and_catalogue_pages_render(client, db):
    call_command("seed_catalogue")
    DestinationRate.objects.filter(destination__name="Murree").update(
        as_of=timezone.localdate() - timedelta(days=120)
    )
    admin = get_user_model().objects.create_superuser("boss@example.com", password="x-Strong-1")
    client.force_login(admin)

    dashboard = client.get(reverse("admin:index"))
    page = dashboard.content.decode()
    assert dashboard.status_code == 200
    assert "Route prices per destination" in page and "Murree" in page
    assert "older than 90 days" in page

    stale = client.get(reverse("admin:trips_destinationrate_changelist"), {"stale": "1"})
    assert stale.status_code == 200
    assert (
        stale.context["cl"].result_count
        == DestinationRate.objects.filter(destination__name="Murree").count()
    )
    for name in (
        "trips_destination_changelist",
        "trips_destinationrate_add",
        "accounts_user_changelist",
        "accounts_user_add",
    ):
        assert client.get(reverse(f"admin:{name}")).status_code == 200
    rate = DestinationRate.objects.first()
    assert (
        client.get(reverse("admin:trips_destinationrate_change", args=[rate.pk])).status_code == 200
    )
