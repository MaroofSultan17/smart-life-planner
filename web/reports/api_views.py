from config.serializers import ApiErrorResponseDto
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from money.api_views import ERRORS, MoneyApiMixin
from money.models import Budget
from money.serializers import BudgetDetailResponseDto
from money.services import budget_summary
from rest_framework import generics, serializers, status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from trips.models import Trip

from reports.models import Report
from reports.money import generate_money_report, money_report_source
from reports.serializers import ReportCreateRequestDto, ReportResponseDto
from reports.services import ReportFailed, generate_trip_report
from reports.services import render as render_pdf
from reports.views import pdf_response


class ReportApiError(APIException):
    status_code = 503
    default_detail = "The PDF could not be created. Please try again."
    default_code = "service_unavailable"


@method_decorator(never_cache, name="dispatch")
class ReportListView(MoneyApiMixin, generics.ListAPIView):
    serializer_class = ReportResponseDto
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "report_generation"

    def get_throttles(self):
        return [] if self.request.method == "GET" else super().get_throttles()

    def get_queryset(self):
        return Report.objects.filter(owner=self.request.user)

    @extend_schema(
        operation_id="reports_list",
        tags=["Reports"],
        summary="List your generated reports",
        description="Session required. Only your own reports, newest first, 25 per page.",
        responses={200: ReportResponseDto(many=True), 403: ApiErrorResponseDto},
    )
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(
        operation_id="reports_create",
        tags=["Reports"],
        summary="Generate a saved trip or money PDF report",
        description=(
            "Active session and CSRF required. Uses the trip's current saved revision and its "
            "accepted snapshot, never live prices. The first request for a revision renders and "
            "records a report (201); repeats return that same report (200). A later trip save "
            "creates a new revision and a new report; older reports never change. Another user's "
            "trip is 404. A render failure is 503 and records nothing. Alternatively supply "
            "budget_id and source_token from the money preview endpoint. No extra confirmation "
            "is needed for saved money. Stale money source token is 409; current report reuses "
            "one immutable snapshot including carry/refunds. Never combines currencies."
        ),
        request=ReportCreateRequestDto,
        responses={
            201: ReportResponseDto,
            200: ReportResponseDto,
            403: ApiErrorResponseDto,
            404: ApiErrorResponseDto,
            409: ApiErrorResponseDto,
            422: ApiErrorResponseDto,
            429: OpenApiResponse(ApiErrorResponseDto, description="Rate limited; see Retry-After."),
            503: ApiErrorResponseDto,
        },
    )
    def post(self, request):
        dto = ReportCreateRequestDto(data=request.data)
        dto.is_valid(raise_exception=True)
        try:
            if "budget_id" in dto.validated_data:
                report, _, created = generate_money_report(owner=request.user, **dto.validated_data)
            else:
                trip = get_object_or_404(Trip, pk=dto.validated_data["trip_id"], owner=request.user)
                report, _, created = generate_trip_report(owner=request.user, trip=trip)
        except ReportFailed as exc:
            raise ReportApiError() from exc
        code = status.HTTP_201_CREATED if created else status.HTTP_200_OK

        return Response(ReportResponseDto(report).data, status=code)


class MoneyReportPreviewResponseDto(serializers.Serializer):
    source_token = serializers.CharField(
        help_text="Opaque reviewed source revision; submit unchanged when generating."
    )
    summary = BudgetDetailResponseDto(
        help_text=(
            "Canonical selected period. PDF includes all prior refund groups, not only this page."
        )
    )


class MoneyReportPreviewView(MoneyApiMixin, APIView):
    @extend_schema(
        operation_id="money_report_preview",
        tags=["Reports"],
        summary="Preview saved money before generating",
        description=(
            "Session required, owned budget only. Read-only canonical totals and dependency token"
            " for POST /api/v1/reports/. No history row created. Explicit 422 if PDF exceeds 1000"
            " earlier refund groups. Source edits invalidate the token, including historical "
            "carry and received refunds. Current category limit 200. GET only; failures never "
            "fabricate zero totals."
        ),
        responses={200: MoneyReportPreviewResponseDto, **ERRORS},
    )
    def get(self, request, budget_id):
        from django.db import transaction

        with transaction.atomic():
            _, token = money_report_source(request.user, budget_id)
            budget = get_object_or_404(Budget, owner=request.user, pk=budget_id)
            summary = budget_summary(request.user, budget)
        return Response(
            MoneyReportPreviewResponseDto({"source_token": token, "summary": summary}).data
        )


@method_decorator(never_cache, name="dispatch")
class ReportDownloadView(APIView):
    @extend_schema(
        operation_id="reports_download",
        tags=["Reports"],
        summary="Download an existing report as PDF",
        description="Streams the stored snapshot as application/pdf. Another user's report is 404.",
        responses={
            (200, "application/pdf"): OpenApiTypes.BINARY,
            403: ApiErrorResponseDto,
            404: ApiErrorResponseDto,
            503: ApiErrorResponseDto,
        },
    )
    def get(self, request, report_id):
        report = get_object_or_404(Report, pk=report_id, owner=request.user)
        try:
            return pdf_response(report, render_pdf(report))
        except ReportFailed as exc:
            raise ReportApiError() from exc
