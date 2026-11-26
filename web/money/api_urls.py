from django.urls import path

from money import api_views

app_name = "money_api"
urlpatterns = [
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
