"""Trip Optimizer: budget verdict and bounded, ranked alternatives.

Every candidate is priced by services.quote_from_rate, the same calculator as the quote itself.
"""

import logging

from django.db import InterfaceError, OperationalError

from trips.calculations import CostDataMissing, TripInputError
from trips.services import (
    MAX_CATALOGUE_PROFILES,
    CatalogueUnavailable,
    active_rates,
    quote_from_rate,
)

logger = logging.getLogger(__name__)
MAX_ALTERNATIVES = 3
FAMILY_LABELS = {
    "fewer_travellers": "Fewer travellers",
    "shorter_trip": "Shorter trip",
    "other_destination": "Another destination",
    "cheaper_choice": "Cheaper choices",
}


def verdict(total_minor, budget_minor):
    if total_minor < budget_minor:
        return "within"
    if total_minor == budget_minor:
        return "exact"
    return "over"


def _departure_rates(quote):
    try:
        rates = list(
            active_rates()
            .select_related("destination")
            .filter(departure_city__iexact=quote["departure_city"], currency=quote["currency"])
            .order_by("destination_id", "tier", "transport", "stay", "pk")[
                : MAX_CATALOGUE_PROFILES + 1
            ]
        )
    except (OperationalError, InterfaceError) as exc:
        logger.error("Alternative search failed (%s).", type(exc).__name__)
        raise CatalogueUnavailable(
            "Alternatives are temporarily unavailable. Please try again."
        ) from exc
    if len(rates) > MAX_CATALOGUE_PROFILES:
        raise CatalogueUnavailable("The route catalogue is too large to compare alternatives.")

    return rates


def _price(rate, travellers, days, budget_minor):
    try:
        return quote_from_rate(rate, travellers=travellers, days=days, budget_minor=budget_minor)
    except CostDataMissing, TripInputError:
        return None


def _changes(original, candidate):
    changes = []
    if candidate["destination"].pk != original["destination"].pk:
        changes.append(f"Destination: {candidate['destination'].name}")
    for key, label in (("travellers", "Travellers"), ("days", "Days")):
        if candidate[key] != original[key]:
            changes.append(f"{label}: {original[key]} → {candidate[key]}")
    for key, label in (("tier", "Tier"), ("transport", "Transport"), ("stay", "Stay")):
        if candidate[key] != original[key]:
            changes.append(f"{label}: {candidate[key].capitalize()}")

    return changes


def find_alternatives(quote):
    """Return the verdict, up to three fitting alternatives and separate budget suggestions."""
    budget = quote["budget_minor"]
    total = quote["total_minor"]
    result = {
        "verdict": verdict(total, budget),
        "difference_minor": abs(budget - total),
        "emergency_pushes_over": total > budget >= quote["subtotal_minor"],
        "alternatives": [],
        "funding": None,
        "cheapest": None,
    }
    rates = _departure_rates(quote)
    current = next((rate for rate in rates if rate.pk == quote["rate_id"]), None)
    over = total > budget
    found = {}

    def consider(family, rate, travellers, days, must_beat=None):
        key = (rate.pk, travellers, days)
        if key == (quote["rate_id"], quote["travellers"], quote["days"]) or key in found:
            return False
        candidate = _price(rate, travellers, days, budget)
        if candidate is None or candidate["total_minor"] > budget:
            return False
        if must_beat is not None and candidate["total_minor"] >= must_beat:
            return False
        found[key] = (family, candidate)
        return True

    if over and current is not None:
        # Room counts step, so test each smaller count instead of assuming linear cost.
        for travellers in range(quote["travellers"] - 1, 0, -1):
            if consider("fewer_travellers", current, travellers, quote["days"]):
                break
        for days in range(quote["days"] - 1, 0, -1):
            if consider("shorter_trip", current, quote["travellers"], days):
                break
    choice = (quote["tier"], quote["transport"], quote["stay"])
    for rate in rates:
        if rate.destination_id != quote["destination"].pk:
            if (rate.tier, rate.transport, rate.stay) == choice:
                consider("other_destination", rate, quote["travellers"], quote["days"])
        else:
            consider("cheaper_choice", rate, quote["travellers"], quote["days"], must_beat=total)

    kind = quote["destination"].destination_type

    def rank(item):
        candidate = item[1]
        return (
            not (kind and candidate["destination"].destination_type == kind),
            -candidate["travellers"],
            -candidate["days"],
            candidate["total_minor"],
            candidate["destination"].pk,
            candidate["tier"],
            candidate["transport"],
            candidate["stay"],
        )

    for family, candidate in sorted(found.values(), key=rank)[:MAX_ALTERNATIVES]:
        result["alternatives"].append(
            {
                "family": family,
                "family_label": FAMILY_LABELS[family],
                "changes": _changes(quote, candidate),
                "remaining_minor": budget - candidate["total_minor"],
                "quote": candidate,
            }
        )
    if over:
        result["funding"] = {"minimum_budget_minor": total, "extra_minor": total - budget}
    if over and not result["alternatives"]:
        priced = [q for q in (_price(rate, 1, 1, budget) for rate in rates) if q is not None]
        if priced:
            result["cheapest"] = min(
                priced, key=lambda q: (q["total_minor"], q["destination"].pk, q["rate_id"])
            )

    return result
