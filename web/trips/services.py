import logging

from django.db import IntegrityError, InterfaceError, OperationalError, transaction
from django.utils import timezone

from trips.calculations import CostDataMissing, TripInputError, TripRates, calculate_trip_estimate
from trips.models import DestinationRate, Trip

logger = logging.getLogger(__name__)
MAX_CATALOGUE_PROFILES = 500


class CatalogueUnavailable(Exception):
    pass


def active_rates():
    return DestinationRate.objects.filter(
        active=True, destination__active=True, as_of__lte=timezone.localdate()
    )


def catalogue_profiles():
    try:
        profiles = list(
            active_rates().values(
                "destination_id",
                "destination__name",
                "departure_city",
                "tier",
                "transport",
                "stay",
                "as_of",
                "room_capacity",
            )[: MAX_CATALOGUE_PROFILES + 1]
        )
    except (OperationalError, InterfaceError) as exc:
        logger.error("Catalogue read failed (%s).", type(exc).__name__)
        raise CatalogueUnavailable(
            "Destination prices are temporarily unavailable. Please try again."
        ) from exc
    if len(profiles) > MAX_CATALOGUE_PROFILES:
        raise CatalogueUnavailable(
            "The route catalogue needs a narrower coverage configuration. "
            "Please contact an administrator."
        )

    return profiles


def estimate_trip(
    *,
    destination_id,
    departure_city,
    tier,
    transport,
    stay,
    travellers,
    days,
    budget_minor,
    currency="PKR",
    nights=None,
):
    if type(destination_id) is not int or destination_id < 1:
        raise TripInputError({"destination_id": "Choose an available destination."})
    if (
        not isinstance(departure_city, str)
        or not departure_city.strip()
        or len(departure_city) > 100
    ):
        raise TripInputError({"departure_city": "Choose a departure city from the catalogue."})
    if nights is not None and (
        type(nights) is not int or type(days) is not int or nights != days - 1
    ):
        raise TripInputError({"nights": "Nights must equal days minus one."})
    try:
        rate = (
            active_rates()
            .select_related("destination")
            .filter(
                destination_id=destination_id,
                departure_city__iexact=departure_city.strip(),
                tier=tier,
                transport=transport,
                stay=stay,
            )
            .first()
        )
    except (OperationalError, InterfaceError) as exc:
        logger.error("Estimate catalogue lookup failed (%s).", type(exc).__name__)
        raise CatalogueUnavailable(
            "Destination prices are temporarily unavailable. Please try again."
        ) from exc
    if rate is None:
        raise TripInputError(
            {
                "departure_city": (
                    "No dated estimate covers this destination and preference combination. "
                    "Choose an available route."
                )
            }
        )
    try:
        return quote_from_rate(
            rate, travellers=travellers, days=days, budget_minor=budget_minor, currency=currency
        )
    except CostDataMissing as exc:
        raise CatalogueUnavailable(str(exc)) from exc


def quote_from_rate(rate, *, travellers, days, budget_minor, currency="PKR"):
    """The one place a catalogue rate becomes a quote; Optimizer candidates reuse it."""
    rates = TripRates(
        transport_minor=rate.transport_minor,
        food_minor=rate.food_minor,
        activities_minor=rate.activities_minor,
        other_minor=rate.other_minor,
        room_minor=rate.room_minor,
        room_capacity=rate.room_capacity,
        currency=rate.currency,
    )
    result = calculate_trip_estimate(
        travellers=travellers,
        days=days,
        budget_minor=budget_minor,
        rates=rates,
        destination_name=rate.destination.name,
        currency=currency,
    )
    result.update(
        {
            "rate_id": rate.pk,
            "destination": rate.destination,
            "departure_city": rate.departure_city,
            "tier": rate.tier,
            "transport": rate.transport,
            "stay": rate.stay,
            "as_of": rate.as_of,
            "catalogue_revision": rate.revision,
        }
    )

    return result


def snapshot(quote):
    """JSON-safe copy of a quote: what pages, the API and saved trips display."""
    destination = quote["destination"]
    data = {key: value for key, value in quote.items() if key != "destination"}
    data.update(
        destination={
            "id": destination.pk,
            "name": destination.name,
            "region": destination.region,
            "destination_type": destination.destination_type,
        },
        as_of=quote["as_of"].isoformat(),
        catalogue_revision=quote["catalogue_revision"].isoformat(),
    )

    return data


class StaleTrip(Exception):
    pass


class ReplayConflict(Exception):
    pass


def save_trip(*, owner, quote, save_token, trip=None, expected_revision=None):
    """Save a reviewed quote atomically. A replayed token returns the earlier save."""
    fields = {
        "destination_rate_id": quote["rate_id"],
        "currency": quote["currency"],
        "departure_city": quote["departure_city"],
        "travellers": quote["travellers"],
        "days": quote["days"],
        "nights": quote["nights"],
        "budget_minor": quote["budget_minor"],
        "accepted_rate_revision": quote["catalogue_revision"],
        "estimate_snapshot": snapshot(quote),
    }
    with transaction.atomic():
        if trip is None:
            existing = (
                Trip.objects.select_for_update()
                .filter(owner=owner, create_token=save_token)
                .first()
            )
            if existing is None:
                try:
                    with transaction.atomic():
                        return Trip.objects.create(
                            owner=owner,
                            create_token=save_token,
                            last_save_token=save_token,
                            **fields,
                        )
                except IntegrityError:
                    existing = Trip.objects.get(owner=owner, create_token=save_token)
            return _replayed(existing, fields)
        locked = Trip.objects.select_for_update().get(pk=trip.pk, owner=owner)
        if locked.last_save_token == save_token:
            return _replayed(locked, fields)
        if locked.revision != expected_revision:
            raise StaleTrip()
        for name, value in fields.items():
            setattr(locked, name, value)
        locked.revision += 1
        locked.last_save_token = save_token
        locked.saved_at = timezone.now()
        locked.save()

        return locked


def _replayed(trip, fields):
    inputs = ("destination_rate_id", "travellers", "days", "budget_minor")
    if any(getattr(trip, name) != fields[name] for name in inputs):
        raise ReplayConflict()

    return trip
