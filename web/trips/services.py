import logging

from django.db import InterfaceError, OperationalError
from django.utils import timezone

from trips.calculations import CostDataMissing, TripInputError, TripRates, calculate_trip_estimate
from trips.models import DestinationRate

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
    rates = TripRates(
        transport_minor=rate.transport_minor,
        food_minor=rate.food_minor,
        activities_minor=rate.activities_minor,
        other_minor=rate.other_minor,
        room_minor=rate.room_minor,
        room_capacity=rate.room_capacity,
        currency=rate.currency,
    )
    try:
        result = calculate_trip_estimate(
            travellers=travellers,
            days=days,
            budget_minor=budget_minor,
            rates=rates,
            destination_name=rate.destination.name,
            currency=currency,
        )
    except CostDataMissing as exc:
        raise CatalogueUnavailable(str(exc)) from exc
    result.update(
        {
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
