import json
from datetime import timedelta

from accounts.models import User
from currency import format_money
from django.contrib.admin.models import LogEntry
from django.urls import reverse
from django.utils import timezone
from trips.calculations import MAX_BUDGET_MINOR, CostDataMissing
from trips.models import Destination, DestinationRate
from trips.services import quote_from_rate

STALE_AFTER_DAYS = 90
SAMPLE_TRAVELLERS = 2
SAMPLE_DAYS = 3


def _typical_estimates(rates):
    """Cheapest 2-traveller, 3-day estimate per destination, priced by the real calculator."""
    cheapest = {}
    for rate in rates:
        try:
            quote = quote_from_rate(
                rate, travellers=SAMPLE_TRAVELLERS, days=SAMPLE_DAYS, budget_minor=MAX_BUDGET_MINOR
            )
        except CostDataMissing:
            continue
        name = rate.destination.name
        if name not in cheapest or quote["total_minor"] < cheapest[name]:
            cheapest[name] = quote["total_minor"]

    return sorted(cheapest.items(), key=lambda item: item[1])


def dashboard_callback(request, context):
    """Admin home: catalogue health at a glance. No saved-trip or money records are shown."""
    today = timezone.localdate()
    stale_before = today - timedelta(days=STALE_AFTER_DAYS)
    rates_url = reverse("admin:trips_destinationrate_changelist")
    rates = list(
        DestinationRate.objects.filter(active=True, destination__active=True).select_related(
            "destination"
        )
    )
    destinations = list(Destination.objects.order_by("name"))
    active = [destination for destination in destinations if destination.active]
    cities = sorted({rate.departure_city for rate in rates})
    counts = {}
    for rate in rates:
        key = (rate.destination_id, rate.departure_city)
        counts[key] = counts.get(key, 0) + 1
    peak = max(counts.values(), default=1)
    coverage = [
        {
            "name": destination.name,
            "kind": destination.destination_type,
            "cells": [
                {
                    "city": city,
                    "count": counts.get((destination.pk, city), 0),
                    "level": round(counts.get((destination.pk, city), 0) / peak, 2),
                    "href": f"{rates_url}?destination__id__exact={destination.pk}&q={city}",
                }
                for city in cities
            ],
        }
        for destination in active
    ]
    stale = [rate for rate in rates if rate.as_of < stale_before]
    unpriced = [d.name for d in active if not any(r.destination_id == d.pk for r in rates)]
    typical = _typical_estimates(rates)

    tiles = [
        {
            "label": "Destinations live",
            "value": len(active),
            "note": f"{len(destinations) - len(active)} hidden",
            "icon": "landscape",
            "href": reverse("admin:trips_destination_changelist"),
        },
        {
            "label": "Route prices",
            "value": len(rates),
            "note": f"From {len(cities)} departure cit{'y' if len(cities) == 1 else 'ies'}",
            "icon": "route",
            "href": rates_url,
        },
        {
            "label": f"Older than {STALE_AFTER_DAYS} days",
            "value": len(stale),
            "note": "Need a fresh review date" if stale else "All recently reviewed",
            "icon": "schedule",
            "href": f"{rates_url}?stale=1",
            "warn": bool(stale),
        },
    ]
    if request.user.has_perm("accounts.view_user"):
        tiles.append(
            {
                "label": "Planner accounts",
                "value": User.objects.filter(is_staff=False).count(),
                "note": f"{User.objects.filter(is_staff=True).count()} staff",
                "icon": "group",
                "href": reverse("admin:accounts_user_changelist"),
            }
        )
    checks = [
        {
            "ok": not unpriced,
            "title": "Every live destination has prices",
            "detail": ", ".join(unpriced) + " missing"
            if unpriced
            else "Planners can quote all of them",
        },
        {
            "ok": not stale,
            "title": "Prices reviewed in the last 90 days",
            "detail": f"{len(stale)} to review" if stale else f"Checked against {today:%d %b %Y}",
        },
        {
            "ok": len(cities) > 1,
            "title": "More than one departure city",
            "detail": ", ".join(cities) or "No departure cities yet",
        },
    ]
    recent = LogEntry.objects.select_related("user", "content_type").order_by("-action_time")
    if not request.user.is_superuser:
        recent = recent.filter(user=request.user)
    chart = {
        "labels": [name for name, _ in typical],
        "datasets": [
            {
                "label": "PKR",
                "data": [total // 100 for _, total in typical],
                "backgroundColor": "var(--color-primary-600)",
                "borderRadius": 6,
                "barThickness": 16,
            }
        ],
    }
    chart_options = {
        "indexAxis": "y",
        "responsive": True,
        "maintainAspectRatio": False,
        "animation": {"duration": 700, "easing": "easeOutQuart"},
        "plugins": {"legend": {"display": False}},
        "scales": {
            "x": {
                "beginAtZero": True,
                "grid": {"color": "rgba(127,127,127,0.15)"},
                "border": {"display": False},
                "title": {"display": True, "text": "PKR, cheapest available option"},
            },
            "y": {"grid": {"display": False}, "border": {"display": False}},
        },
    }
    actions = (
        ("Add route price", "admin:trips_destinationrate_add", "add", "trips.add_destinationrate"),
        ("Add destination", "admin:trips_destination_add", "add_location", "trips.add_destination"),
    )
    context.update(
        {
            "title": "Dashboard",
            "today": today,
            "tiles": tiles,
            "checks": checks,
            "cities": cities,
            "coverage": coverage,
            "typical": [(name, format_money(total)) for name, total in typical],
            "typical_chart": json.dumps(chart),
            "typical_options": json.dumps(chart_options),
            "typical_height": 40 + 34 * len(typical),
            "sample": f"{SAMPLE_TRAVELLERS} travellers, {SAMPLE_DAYS} days",
            "recent": list(recent[:6]),
            "actions": [
                (label, reverse(name), icon)
                for label, name, icon, perm in actions
                if request.user.has_perm(perm)
            ]
            + [("Open planner", "/trips/new/", "open_in_new")],
        }
    )

    return context
