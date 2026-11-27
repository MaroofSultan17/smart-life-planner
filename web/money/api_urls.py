from django.urls import path

from money import allocation_api, api_views, expense_api_views

app_name = "money_api"
urlpatterns = [
    path(
        "budgets/<int:budget_id>/allocation/preview/",
        allocation_api.AllocationPreviewView.as_view(),
        name="allocation-preview",
    ),
    path(
        "budgets/<int:budget_id>/allocation/apply/",
        allocation_api.AllocationApplyView.as_view(),
        name="allocation-apply",
    ),
    path("dashboard/", api_views.DashboardView.as_view(), name="dashboard-detail"),
    path("expenses/", expense_api_views.ExpenseListView.as_view(), name="expense-list"),
    path(
        "expenses/<int:expense_id>/",
        expense_api_views.ExpenseDetailView.as_view(),
        name="expense-detail",
    ),
    path(
        "expenses/<int:expense_id>/refunds/",
        expense_api_views.RefundListView.as_view(),
        name="refund-list",
    ),
    path("funds/", api_views.FundsView.as_view(), name="funds-detail"),
    path("funds/opening-balance/", api_views.OpeningBalanceView.as_view(), name="opening-balance"),
    path("income/", api_views.IncomeListView.as_view(), name="income-list"),
    path("budgets/", api_views.BudgetListView.as_view(), name="budget-list"),
    path("budgets/<int:budget_id>/", api_views.BudgetDetailView.as_view(), name="budget-detail"),
    path(
        "budgets/<int:budget_id>/categories/",
        api_views.CategoryListView.as_view(),
        name="category-list",
    ),
    path(
        "budgets/<int:budget_id>/categories/<int:category_id>/",
        api_views.CategoryDetailView.as_view(),
        name="category-detail",
    ),
]
