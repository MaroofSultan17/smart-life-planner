import uuid

from currency import format_money
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import InterfaceError, OperationalError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from trips.calculations import TripInputError
from trips.forms import TripEstimateForm, TripSaveForm, budget_text
from trips.models import Trip
from trips.optimizer import find_alternatives, verdict
from trips.services import (
    CatalogueUnavailable,
    ReplayConflict,
    StaleTrip,
    catalogue_profiles,
    estimate_trip,
    save_trip,
    snapshot,
)

UNAVAILABLE = "Destination prices are temporarily unavailable. Please try again."
FORM_FIELDS = {"destination_id": "destination", "budget_minor": "budget"}


def _chart(labels, amounts, currency="PKR"):
    return {
        "labels": labels,
        "amounts_minor": amounts,
        "formatted_amounts": [format_money(amount, currency) for amount in amounts],
    }


def breakdown_chart(quote):
    lines = quote["lines"] + [
        {"label": "Emergency buffer", "amount_minor": quote["emergency_minor"]}
    ]
    return _chart([line["label"] for line in lines], [line["amount_minor"] for line in lines])


def _quote_context(quote):
    search = find_alternatives(quote)
    alternatives = [
        {**alternative, "quote": snapshot(alternative["quote"])}
        for alternative in search["alternatives"]
    ]
    labels = ["Your budget", "This plan"] + [
        f"Option {index}: {alt['quote']['destination']['name']}"
        for index, alt in enumerate(alternatives, start=1)
    ]
    amounts = [quote["budget_minor"], quote["total_minor"]] + [
        alt["quote"]["total_minor"] for alt in alternatives
    ]
    return {
        "quote": snapshot(quote),
        "search": search,
        "verdict": search["verdict"],
        "alternatives": alternatives,
        "cheapest": search["cheapest"] and snapshot(search["cheapest"]),
        "chart_data": breakdown_chart(quote),
        "compare_data": _chart(labels, amounts),
        "save_token": uuid.uuid4(),
    }


def _planner(request, *, trip=None, saving=False):
    """New/edit page. A POST previews; with saving=True it saves the reviewed preview."""
    data = request.POST if request.method == "POST" else None
    context = {"trip": trip, "quote": None, "profiles": [], "notice": "", "unavailable": ""}
    try:
        profiles = catalogue_profiles()
    except CatalogueUnavailable, OperationalError, InterfaceError:
        context.update(form=None, unavailable=UNAVAILABLE)
        return render(request, "trips/new.html", context, status=503)
    initial = None
    if trip is not None:
        rate = trip.destination_rate
        initial = {
            "destination": rate.destination_id,
            "departure_city": trip.departure_city,
            "tier": rate.tier,
            "transport": rate.transport,
            "stay": rate.stay,
            "travellers": trip.travellers,
            "days": trip.days,
            "budget": budget_text(trip.budget_minor),
        }
    form = TripEstimateForm(data, profiles=profiles, initial=initial)
    context.update(form=form, profiles=profiles, catalogue_empty=not profiles)
    if data is None or not form.is_valid():
        return render(request, "trips/new.html", context)
    values = form.cleaned_data
    status = 200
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
        if saving:
            review = TripSaveForm(data)
            if not review.is_valid():
                form.add_error(None, "Calculate the estimate again before saving.")
                return render(request, "trips/new.html", context, status=422)
            reviewed = review.cleaned_data
            if (
                reviewed["reviewed_revision"] != quote["catalogue_revision"].isoformat()
                or reviewed["reviewed_total_minor"] != quote["total_minor"]
            ):
                context["notice"] = (
                    "The estimate changed since you reviewed it. "
                    "Check the updated figures below, then save again."
                )
            else:
                saved = save_trip(
                    owner=request.user,
                    quote=quote,
                    save_token=reviewed["save_token"],
                    trip=trip,
                    expected_revision=reviewed["trip_revision"],
                )
                messages.success(request, "Trip saved." if trip is None else "Changes saved.")
                return redirect(saved)
        context.update(_quote_context(quote))
    except TripInputError as exc:
        for field, message in exc.fields.items():
            name = FORM_FIELDS.get(field, field)
            form.add_error(name if name in form.fields else None, message)
    except CatalogueUnavailable as exc:
        form.add_error(None, str(exc))
        status = 503
    except StaleTrip:
        messages.warning(request, "This trip was changed elsewhere. Review the latest version.")
        return redirect(trip)
    except ReplayConflict:
        form.add_error(None, "This save was already used. Calculate the estimate again.")
        status = 409

    return render(request, "trips/new.html", context, status=status)


def _owned(request, trip_id):
    return get_object_or_404(
        Trip.objects.select_related("destination_rate"), pk=trip_id, owner=request.user
    )


@login_required
@require_GET
@never_cache
def trip_list(request):
    page = Paginator(Trip.objects.filter(owner=request.user), 25).get_page(request.GET.get("page"))
    for trip in page:
        trip.verdict = verdict(trip.estimate_snapshot["total_minor"], trip.budget_minor)
    return render(request, "trips/list.html", {"page": page})


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def trip_new(request):
    return _planner(request)


@login_required
@require_POST
@never_cache
def trip_create(request):
    return _planner(request, saving=True)


@login_required
@require_GET
@never_cache
def trip_detail(request, trip_id):
    trip = _owned(request, trip_id)
    quote = trip.estimate_snapshot
    context = {
        "trip": trip,
        "quote": quote,
        "verdict": verdict(quote["total_minor"], quote["budget_minor"]),
        "chart_data": breakdown_chart(quote),
    }
    return render(request, "trips/detail.html", context)


@login_required
@require_http_methods(["GET", "POST"])
@never_cache
def trip_edit(request, trip_id):
    return _planner(request, trip=_owned(request, trip_id))


@login_required
@require_POST
@never_cache
def trip_update(request, trip_id):
    return _planner(request, trip=_owned(request, trip_id), saving=True)
