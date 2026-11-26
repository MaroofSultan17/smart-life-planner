"""Seed rough sample PKR estimates for local development and demos.

These numbers are hand-picked approximations, not supplier quotes. Run again to refresh as_of.
"""

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from trips.models import Destination, DestinationRate

# name: (region, type, return bus fare per traveller by departure city, return flight fare or {},
#        base hotel room per night, activities per traveller for the trip). All whole PKR.
DESTINATIONS = {
    "Murree": (
        "Punjab",
        "Hill station",
        {"Islamabad": 1200, "Lahore": 5500, "Karachi": 16000},
        {},
        8000,
        2000,
    ),
    "Nathiagali": (
        "Khyber Pakhtunkhwa",
        "Hill station",
        {"Islamabad": 1600, "Lahore": 6000, "Karachi": 16500},
        {},
        9000,
        2000,
    ),
    "Swat": (
        "Khyber Pakhtunkhwa",
        "Valley",
        {"Islamabad": 3000, "Lahore": 6500, "Karachi": 17000},
        {},
        7000,
        3000,
    ),
    "Kalam": (
        "Khyber Pakhtunkhwa",
        "Valley",
        {"Islamabad": 4000, "Lahore": 7500, "Karachi": 18000},
        {},
        6500,
        3500,
    ),
    "Naran": (
        "Khyber Pakhtunkhwa",
        "Valley",
        {"Islamabad": 4000, "Lahore": 7500, "Karachi": 18000},
        {},
        7500,
        4000,
    ),
    "Hunza": (
        "Gilgit-Baltistan",
        "Mountains",
        {"Islamabad": 9000, "Lahore": 12000, "Karachi": 22000},
        {"Islamabad": 30000, "Lahore": 38000, "Karachi": 50000},
        9000,
        5000,
    ),
    "Skardu": (
        "Gilgit-Baltistan",
        "Mountains",
        {"Islamabad": 10000, "Lahore": 13000, "Karachi": 23000},
        {"Islamabad": 36000, "Lahore": 42000, "Karachi": 55000},
        9000,
        6000,
    ),
    "Lahore": (
        "Punjab",
        "City",
        {"Islamabad": 5000, "Karachi": 12000},
        {"Islamabad": 25000, "Karachi": 30000},
        10000,
        3000,
    ),
    "Islamabad": (
        "Islamabad Capital Territory",
        "City",
        {"Lahore": 5000, "Karachi": 13000},
        {"Lahore": 25000, "Karachi": 32000},
        12000,
        2500,
    ),
}

# Tier/stay pairs offered, with room multiplier (% of base hotel room).
TIER_STAYS = {
    ("budget", "guesthouse"): 60,
    ("standard", "guesthouse"): 80,
    ("standard", "hotel"): 100,
    ("premium", "hotel"): 220,
}
TIER = {  # food per traveller per day, activities %, trip misc allowance, transport %
    "budget": (1500, 70, 3000, 100),
    "standard": (2500, 100, 5000, 100),
    "premium": (5000, 160, 10000, 130),
}
CAR_SHARE = 250  # car cost per traveller as % of bus fare


def sample_rates():
    for name, (region, kind, bus, flight, room, activities) in DESTINATIONS.items():
        for city, bus_fare in bus.items():
            fares = {"bus": bus_fare, "car": bus_fare * CAR_SHARE // 100}
            if city in flight:
                fares["flight"] = flight[city]
            for (tier, stay), room_pct in TIER_STAYS.items():
                food, activity_pct, other, transport_pct = TIER[tier]
                for transport, fare in fares.items():
                    yield (
                        name,
                        region,
                        kind,
                        city,
                        tier,
                        transport,
                        stay,
                        {
                            "transport_minor": fare * transport_pct,  # PKR → paisa: ×100 / 100%
                            "room_minor": room * room_pct,
                            "room_capacity": 2,
                            "food_minor": food * 100,
                            "activities_minor": activities * activity_pct,
                            "other_minor": other * 100,
                        },
                    )


class Command(BaseCommand):
    help = "Create or refresh sample destination route estimates (not live supplier prices)."

    @transaction.atomic
    def handle(self, *args, **options):
        today = timezone.localdate()
        count = 0
        for name, region, kind, city, tier, transport, stay, prices in sample_rates():
            destination, _ = Destination.objects.update_or_create(
                name=name, defaults={"region": region, "destination_type": kind}
            )
            DestinationRate.objects.update_or_create(
                destination=destination,
                departure_city=city,
                tier=tier,
                transport=transport,
                stay=stay,
                defaults={**prices, "as_of": today, "active": True},
            )
            count += 1
        self.stdout.write(
            self.style.SUCCESS(f"Seeded {count} sample route estimates as of {today}.")
        )
