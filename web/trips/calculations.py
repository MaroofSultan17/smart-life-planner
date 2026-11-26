from dataclasses import dataclass

MAX_BUDGET_MINOR = 1_000_000_000
MAX_RATE_MINOR = 1_000_000_000
MAX_TOTAL_MINOR = 10_000_000_000_000
MAX_TRAVELLERS = 50
MAX_DAYS = 30
TIERS = (("budget", "Budget"), ("standard", "Standard"), ("premium", "Premium"))
TRANSPORTS = (("bus", "Bus"), ("car", "Car"), ("flight", "Flight"))
STAYS = (("hotel", "Hotel"), ("guesthouse", "Guesthouse"))


class TripInputError(ValueError):
    def __init__(self, fields):
        self.fields = fields
        super().__init__("Check the trip details.")


class CostDataMissing(ValueError):
    pass


@dataclass(frozen=True)
class TripRates:
    transport_minor: int
    food_minor: int
    activities_minor: int
    other_minor: int
    room_minor: int | None = None
    room_capacity: int | None = None
    currency: str = "PKR"


def calculate_trip_estimate(
    *,
    travellers: int,
    days: int,
    budget_minor: int,
    rates: TripRates,
    destination_name: str,
    currency: str = "PKR",
) -> dict:
    for name, value, upper in (
        ("travellers", travellers, MAX_TRAVELLERS),
        ("days", days, MAX_DAYS),
        ("budget_minor", budget_minor, MAX_BUDGET_MINOR),
    ):
        if type(value) is not int or not 1 <= value <= upper:
            raise TripInputError({name: f"Enter a whole number between 1 and {upper}."})
    if currency != "PKR" or rates.currency != currency:
        raise TripInputError({"currency": "These destination estimates are available in PKR only."})
    for value in (
        rates.transport_minor,
        rates.food_minor,
        rates.activities_minor,
        rates.other_minor,
    ):
        if type(value) is not int or not 0 <= value <= MAX_RATE_MINOR:
            raise CostDataMissing(f"Cost data missing for {destination_name}.")
    nights = days - 1
    rooms = 0
    if nights:
        if (
            type(rates.room_minor) is not int
            or not 0 <= rates.room_minor <= MAX_RATE_MINOR
            or type(rates.room_capacity) is not int
            or not 1 <= rates.room_capacity <= MAX_TRAVELLERS
        ):
            raise CostDataMissing(f"Overnight cost data missing for {destination_name}.")
        rooms = (travellers + rates.room_capacity - 1) // rates.room_capacity
    lines = []
    for code, label, quantity, unit, price in (
        ("transport", "Transport", travellers, "per traveller, return trip", rates.transport_minor),
        ("stay", "Stay", rooms * nights, "per room/night", rates.room_minor if nights else None),
        ("food", "Food", travellers * days, "per traveller/day", rates.food_minor),
        (
            "activities",
            "Activities",
            travellers,
            "per traveller, whole trip",
            rates.activities_minor,
        ),
        ("other", "Other", 1, "whole-trip allowance", rates.other_minor),
    ):
        lines.append(
            {
                "code": code,
                "label": label,
                "quantity": quantity,
                "unit": unit,
                "unit_amount_minor": price,
                "amount_minor": quantity * price if price is not None else 0,
            }
        )
    subtotal = sum(line["amount_minor"] for line in lines)
    emergency = (subtotal + 9) // 10
    total = subtotal + emergency
    if total > MAX_TOTAL_MINOR:
        raise CostDataMissing(
            "This estimate exceeds the supported total. Ask for a revised price set."
        )
    itinerary = []
    for day in range(1, days + 1):
        if days == 1:
            title = f"Travel to {destination_name}, explore and return"
        elif day == 1:
            title = f"Travel to {destination_name}"
        elif day == days:
            title = "Return to your departure city"
        else:
            title = f"Explore {destination_name} at your own pace"
        itinerary.append({"day": day, "title": title, "overnight": day < days})

    return {
        "currency": currency,
        "travellers": travellers,
        "days": days,
        "nights": nights,
        "rooms": rooms,
        "budget_minor": budget_minor,
        "lines": lines,
        "subtotal_minor": subtotal,
        "emergency_minor": emergency,
        "total_minor": total,
        "per_person_minor": (total + travellers - 1) // travellers,
        "itinerary": itinerary,
    }
