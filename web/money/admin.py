from django.contrib import admin
from unfold.admin import ModelAdmin

from money.models import CategoryTemplate


@admin.register(CategoryTemplate)
class CategoryTemplateAdmin(ModelAdmin):
    list_display = ("name", "budget_type", "active", "sort_order")
    list_filter = ("budget_type", "active")
    search_fields = ("name",)
