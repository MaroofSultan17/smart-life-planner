import hashlib
import json
import uuid

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from money.models import Budget
from money.rules import MoneyConflict, MoneyInputError
from money.services import budget_summary

from reports.models import Report
from reports.services import render


@transaction.atomic
def money_report_source(owner, budget_id):
    budget = get_object_or_404(Budget, owner=owner, pk=budget_id)
    summary = budget_summary(owner, budget, refund_page_size=1000)
    # shortcut: cap earlier refund groups at 1000; raise only after measuring PDF memory/time.
    if summary["prior_refund_category_count"] > 1000:
        raise MoneyInputError(
            {"budget_id": "This report exceeds the supported 1,000 earlier refund groups."}
        )
    earlier = list(summary["prior_category_refunds"])
    source = {
        key: summary[key]
        for key in (
            "currency",
            "opening_minor",
            "income_minor",
            "spending_minor",
            "refunds_minor",
            "net_spending_minor",
            "available_minor",
            "planned_minor",
            "funds_revision",
            "month_funds_minor",
            "savings_minor",
            "savings_basis_points",
            "overspent_minor",
            "unplanned_minor",
            "overspent_categories",
        )
    }
    source.update(
        kind=Report.KIND_BUDGET,
        budget_id=budget.pk,
        revision=summary["budget"].revision,
        month=budget.month.isoformat(),
        budget_type=budget.get_budget_type_display(),
        history_start=summary["history_start"].isoformat(),
        planned_limit_minor=summary["budget"].planned_limit_minor,
        categories=[
            {
                "id": cat.pk,
                "name": cat.name,
                "planned_minor": cat.planned_minor,
                "net_minor": cat.net_minor,
                "remaining_minor": cat.remaining_minor,
            }
            for cat in summary["categories"]
        ],
        prior_category_refunds=[
            dict(row, source_month=row["source_month"].isoformat()) for row in earlier
        ],
    )
    token = hashlib.sha256(
        json.dumps(source, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return source, token


def generate_money_report(*, owner, budget_id, source_token):
    source, token = money_report_source(owner, budget_id)
    if source_token != token:
        raise MoneyConflict("Money records changed. Open the preview again before generating.")
    existing = Report.objects.filter(owner=owner, budget_id=budget_id, source_token=token).first()
    if existing is not None:
        return existing, render(existing), False
    now = timezone.now()
    report = Report(
        id=uuid.uuid4(),
        owner=owner,
        kind=Report.KIND_BUDGET,
        budget_id=budget_id,
        source_revision=source["revision"],
        source_token=token,
        currency=source["currency"],
        generated_at=now,
    )
    report.snapshot = dict(
        source,
        report_id=str(report.pk),
        generated_at=timezone.localtime(now).strftime("%Y-%m-%d %H:%M"),
    )
    pdf = render(report)
    with transaction.atomic():
        _, current_token = money_report_source(owner, budget_id)
        if current_token != token:
            raise MoneyConflict("Money records changed during rendering. Refresh the preview.")
        existing = Report.objects.filter(
            owner=owner, budget_id=budget_id, source_token=token
        ).first()
        if existing is None:
            report.save(force_insert=True)
    if existing is not None:
        return existing, render(existing), False
    return report, pdf, True
