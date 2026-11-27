import logging
import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone
from trips.optimizer import verdict

from reports.models import Report
from reports.pdf import render_money_report, render_trip_report

logger = logging.getLogger(__name__)


class ReportFailed(Exception):
    pass


def trip_report_snapshot(trip, *, report_id, generated_at):
    """Everything the PDF shows, copied from the saved trip's accepted snapshot."""
    estimate = trip.estimate_snapshot
    total, budget = estimate["total_minor"], estimate["budget_minor"]
    return {
        "kind": Report.KIND_TRIP,
        "report_id": str(report_id),
        "generated_at": timezone.localtime(generated_at).strftime("%Y-%m-%d %H:%M"),
        "trip_id": trip.pk,
        "trip_revision": trip.revision,
        "saved_at": timezone.localtime(trip.saved_at).strftime("%Y-%m-%d %H:%M"),
        "verdict": verdict(total, budget),
        "remaining_minor": max(budget - total, 0),
        "shortage_minor": max(total - budget, 0),
        "trip": estimate,
    }


def render(report):
    try:
        if report.kind == Report.KIND_BUDGET:
            return render_money_report(report.snapshot)
        return render_trip_report(report.snapshot)
    except Exception as exc:  # Any renderer failure is one user-facing failure state.
        logger.error("Report render failed (%s) for report %s.", type(exc).__name__, report.pk)
        raise ReportFailed("The PDF could not be created. Please try again.") from exc


def generate_trip_report(*, owner, trip):
    """Reuse the report for this saved revision, or render and then record a new one.

    Returns (report, pdf_bytes, created). Nothing is stored unless rendering succeeded.
    """
    existing = Report.objects.filter(owner=owner, trip=trip, source_revision=trip.revision).first()
    if existing is not None:
        return existing, render(existing), False
    now = timezone.now()
    report = Report(
        id=uuid.uuid4(),
        owner=owner,
        trip=trip,
        source_revision=trip.revision,
        currency=trip.currency,
        generated_at=now,
    )
    report.snapshot = trip_report_snapshot(trip, report_id=report.id, generated_at=now)
    pdf = render(report)
    try:
        with transaction.atomic():
            report.save(force_insert=True)
    except IntegrityError:
        # A concurrent request saved this revision first: hand back that one report.
        report = Report.objects.get(owner=owner, trip=trip, source_revision=trip.revision)
        return report, render(report), False

    return report, pdf, True
