from currency import format_money
from django.contrib.auth.decorators import login_required
from django.db import InterfaceError, OperationalError
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from trips.calculations import TripInputError
from trips.forms import TripEstimateForm
from trips.services import CatalogueUnavailable, catalogue_profiles, estimate_trip


@login_required
@require_GET
@never_cache
def trip_list(request):
    return render(request, "trips/list.html")


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def trip_new(request):
    context = {"quote": None, "profiles": [], "unavailable": "", "catalogue_empty": True}
    status = 200
    try:
        profiles = catalogue_profiles()
        form = TripEstimateForm(
            request.POST if request.method == "POST" else None, profiles=profiles
        )
        context.update({"profiles": profiles, "form": form, "catalogue_empty": not profiles})
        if request.method == "POST" and form.is_valid():
            values = form.cleaned_data
            try:
                quote = estimate_trip(
                    destination_id=values["destination"].pk,
                    departure_city=values["departure_city"],
                    tier=values["tier"],
                    transport=values["transport"],
                    stay=values["stay"],
                    travellers=values["travellers"],
                    days=values["days"],
                    budget_minor=values["budget"],
                )
                chart_lines = quote["lines"] + [
                    {"label": "Emergency buffer", "amount_minor": quote["emergency_minor"]}
                ]
                context.update(
                    {
                        "quote": quote,
                        "chart_data": {
                            "labels": [line["label"] for line in chart_lines],
                            "amounts_minor": [line["amount_minor"] for line in chart_lines],
                            "formatted_amounts": [
                                format_money(line["amount_minor"], quote["currency"])
                                for line in chart_lines
                            ],
                        },
                    }
                )
            except TripInputError as exc:
                for field, message in exc.fields.items():
                    name = {"destination_id": "destination", "budget_minor": "budget"}.get(
                        field, field
                    )
                    form.add_error(name if name in form.fields else None, message)
            except CatalogueUnavailable as exc:
                form.add_error(None, str(exc))
                status = 503
        return render(request, "trips/new.html", context, status=status)
    except CatalogueUnavailable, OperationalError, InterfaceError:
        context.update(
            {
                "form": None,
                "unavailable": "Destination prices are temporarily unavailable. Please try again.",
            }
        )

        return render(request, "trips/new.html", context, status=503)
