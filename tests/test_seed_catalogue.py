from django.core.management import call_command
from trips.models import DestinationRate
from trips.services import MAX_CATALOGUE_PROFILES, catalogue_profiles, estimate_trip


def test_seed_catalogue_is_idempotent_and_usable(db):
    call_command("seed_catalogue")
    count = DestinationRate.objects.count()
    call_command("seed_catalogue")
    assert DestinationRate.objects.count() == count
    assert 0 < count <= MAX_CATALOGUE_PROFILES
    assert len(catalogue_profiles()) == count

    rate = DestinationRate.objects.get(
        destination__name="Hunza",
        departure_city="Lahore",
        tier="standard",
        transport="flight",
        stay="hotel",
    )
    estimate = estimate_trip(
        destination_id=rate.destination_id,
        departure_city="Lahore",
        tier="standard",
        transport="flight",
        stay="hotel",
        travellers=2,
        days=4,
        budget_minor=50_000_000,
    )
    assert estimate is not None
    for prices in DestinationRate.objects.values_list(
        "transport_minor", "room_minor", "food_minor"
    ):
        assert all(value > 0 for value in prices)
