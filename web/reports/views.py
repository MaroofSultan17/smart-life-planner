from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from money.rules import MoneyConflict, MoneyInputError
from money.views import money_page
from trips.models import Trip
from trips.optimizer import verdict

from reports.models import Report
from reports.money import generate_money_report, money_report_source
from reports.services import ReportFailed, generate_trip_report
from reports.services import render as render_pdf


def pdf_response(report, pdf):
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{report.filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _preview(request, trip, *, error="", status=200):
    context = {
        "trip": trip,
        "quote": trip.estimate_snapshot,
        "verdict": verdict(trip.estimate_snapshot["total_minor"], trip.budget_minor),
        "reports": Report.objects.filter(owner=request.user, trip=trip),
        "current": Report.objects.filter(
            owner=request.user, trip=trip, source_revision=trip.revision
        ).first(),
        "error": error,
    }
    return render(request, "reports/trip_preview.html", context, status=status)


@login_required
@require_GET
@never_cache
def report_list(request):
    reports = Report.objects.filter(owner=request.user).select_related("trip")
    page = Paginator(reports, 25).get_page(request.GET.get("page"))
    return render(request, "reports/list.html", {"page": page})


@login_required
@require_GET
@never_cache
def trip_preview(request, trip_id):
    return _preview(request, get_object_or_404(Trip, pk=trip_id, owner=request.user))


@login_required
@require_POST
@never_cache
def trip_generate(request, trip_id):
    trip = get_object_or_404(Trip, pk=trip_id, owner=request.user)
    try:
        report, pdf, _ = generate_trip_report(owner=request.user, trip=trip)
    except ReportFailed as exc:
        return _preview(request, trip, error=str(exc), status=503)
    return pdf_response(report, pdf)


@login_required
@require_GET
@never_cache
def report_download(request, report_id):
    report = get_object_or_404(Report, pk=report_id, owner=request.user)
    try:
        return pdf_response(report, render_pdf(report))
    except ReportFailed as exc:
        return render(request, "reports/list.html", {"page": None, "error": str(exc)}, status=503)


class MoneyReportForm(forms.Form):
    source_token = forms.RegexField(
        regex=r"^[0-9a-f]{64}$", max_length=64, widget=forms.HiddenInput
    )


def _money_preview(request, budget_id, *, error="", status=200):
    source, token = money_report_source(request.user, budget_id)
    return render(
        request,
        "reports/money_preview.html",
        {
            "source": source,
            "form": MoneyReportForm(initial={"source_token": token}),
            "error": error,
        },
        status=status,
    )


@money_page
@require_GET
def budget_preview(request, budget_id):
    try:
        return _money_preview(request, budget_id)
    except MoneyInputError as exc:
        return render(
            request, "money/unavailable.html", {"notice": " ".join(exc.fields.values())}, status=422
        )


@money_page
@require_POST
def budget_generate(request, budget_id):
    form = MoneyReportForm(request.POST)
    if not form.is_valid():
        return _money_preview(
            request, budget_id, error="Open the preview before generating.", status=422
        )
    try:
        report, pdf, _ = generate_money_report(
            owner=request.user, budget_id=budget_id, **form.cleaned_data
        )
        return pdf_response(report, pdf)
    except MoneyConflict as exc:
        return _money_preview(request, budget_id, error=str(exc), status=409)
    except MoneyInputError as exc:
        return render(
            request, "money/unavailable.html", {"notice": " ".join(exc.fields.values())}, status=422
        )
    except ReportFailed as exc:
        return _money_preview(request, budget_id, error=str(exc), status=503)
