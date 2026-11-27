from django.contrib import admin
from unfold.admin import ModelAdmin

from money.models import CategoryTemplate


@admin.register(CategoryTemplate)
class CategoryTemplateAdmin(ModelAdmin):
    list_display = ("name", "active", "sort_order")
    list_filter = ("active",)
    search_fields = ("name",)
