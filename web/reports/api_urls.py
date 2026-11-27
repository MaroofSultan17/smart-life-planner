from django.urls import path

from reports.api_views import MoneyReportPreviewView, ReportDownloadView, ReportListView

app_name = "api_reports"
urlpatterns = [
    path(
        "reports/budgets/<int:budget_id>/",
        MoneyReportPreviewView.as_view(),
        name="money-report-preview",
    ),
    path("reports/", ReportListView.as_view(), name="report-list"),
    path(
        "reports/<uuid:report_id>/download/", ReportDownloadView.as_view(), name="report-download"
    ),
]
