from django.urls import path

from money import allocation_views, views

app_name = "money"
urlpatterns = [
    path(
        "budgets/<int:budget_id>/allocation/",
        allocation_views.allocation_plan,
        name="allocation_plan",
    ),
    path(
        "budgets/<int:budget_id>/allocation/apply/",
        allocation_views.allocation_apply,
        name="allocation_apply",
    ),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("budgets/<int:budget_id>/expenses/", views.expense_list, name="expense_list"),
    path("budgets/<int:budget_id>/expenses/new/", views.expense_create, name="expense_create"),
    path(
        "budgets/<int:budget_id>/expenses/<int:expense_id>/",
        views.expense_detail,
        name="expense_detail",
    ),
    path(
        "budgets/<int:budget_id>/expenses/<int:expense_id>/edit/",
        views.expense_edit,
        name="expense_edit",
    ),
    path(
        "budgets/<int:budget_id>/expenses/<int:expense_id>/delete/",
        views.expense_delete,
        name="expense_delete",
    ),
    path(
        "budgets/<int:budget_id>/expenses/<int:expense_id>/refunds/new/",
        views.refund_create,
        name="refund_create",
    ),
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
