import json
from datetime import timedelta

from accounts.models import User
from django.db.models import Count, Q
from django.urls import reverse
from django.utils import timezone
from trips.models import Destination, DestinationRate

STALE_AFTER_DAYS = 90


def dashboard_callback(request, context):
    """Admin home: catalogue health at a glance. No private trip or money data is shown."""
    today = timezone.localdate()
    stale_before = today - timedelta(days=STALE_AFTER_DAYS)
    rates = DestinationRate.objects.filter(active=True, destination__active=True)
    destinations = list(
        Destination.objects.filter(active=True)
        .annotate(
            priced=Count("rates", filter=Q(rates__active=True)),
            stale=Count("rates", filter=Q(rates__active=True, rates__as_of__lt=stale_before)),
        )
        .order_by("name")
    )
    can_see_users = request.user.has_perm("accounts.view_user")
    cards = [
        {
            "title": "Active destinations",
            "value": len(destinations),
            "note": "Shown to planners when priced",
            "icon": "landscape",
            "href": reverse("admin:trips_destination_changelist"),
        },
        {
            "title": "Active route prices",
            "value": rates.count(),
            "note": f"From {rates.values('departure_city').distinct().count()} departure cities",
            "icon": "payments",
            "href": reverse("admin:trips_destinationrate_changelist"),
        },
        {
            "title": f"Prices older than {STALE_AFTER_DAYS} days",
            "value": rates.filter(as_of__lt=stale_before).count(),
            "note": "Review and update the as-of date",
            "icon": "update",
            "href": reverse("admin:trips_destinationrate_changelist") + "?stale=1",
        },
    ]
    if can_see_users:
        cards.append(
            {
                "title": "Planner accounts",
                "value": User.objects.filter(is_staff=False).count(),
                "note": f"{User.objects.filter(is_staff=True).count()} staff",
                "icon": "group",
                "href": reverse("admin:accounts_user_changelist"),
            }
        )
    chart = {
        "labels": [destination.name for destination in destinations],
        "datasets": [
            {
                "label": "Active route prices",
                "data": [destination.priced for destination in destinations],
                "backgroundColor": "var(--color-primary-600)",  # admin theme green
            }
        ],
    }
    context.update(
        {
            "cards": cards,
            "coverage_chart": json.dumps(chart),
            "needs_prices": [d for d in destinations if not d.priced],
            "needs_review": [d for d in destinations if d.stale],
            "add_rate_url": reverse("admin:trips_destinationrate_add"),
            "can_add_rate": request.user.has_perm("trips.add_destinationrate"),
        }
    )

    return context
