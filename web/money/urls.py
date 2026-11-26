from django.urls import path

from money import views

app_name = "money"
urlpatterns = [
    path("funds/", views.funds_detail, name="funds_detail"),
    path("funds/opening-balance/", views.opening_balance_set, name="opening_balance_set"),
    path("funds/income/new/", views.income_create, name="income_create"),
    path("budgets/", views.budget_list, name="budget_list"),
    path("budgets/new/", views.budget_create, name="budget_create"),
    path("budgets/<int:budget_id>/", views.budget_detail, name="budget_detail"),
    path("budgets/<int:budget_id>/edit/", views.budget_edit, name="budget_edit"),
    path("budgets/<int:budget_id>/categories/", views.budget_categories, name="budget_categories"),
    path(
        "budgets/<int:budget_id>/categories/<int:category_id>/edit/",
        views.budget_categories,
        name="category_edit",
    ),
    path(
        "budgets/<int:budget_id>/categories/<int:category_id>/delete/",
        views.category_delete,
        name="category_delete",
    ),
]
