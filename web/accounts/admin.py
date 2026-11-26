from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied

from accounts.forms import AccountAdminPasswordChangeForm, SignupForm
from accounts.models import User


@admin.register(User)
class AccountAdmin(UserAdmin):
    add_form = SignupForm
    change_password_form = AccountAdminPasswordChangeForm
    list_display = ("email", "is_active", "is_staff")
    ordering = ("email",)
    search_fields = ("email",)
    actions = None
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        (
            "Access",
            {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")},
        ),
    )
    add_fieldsets = ((None, {"fields": ("email", "password1", "password2")}),)

    def get_queryset(self, request):
        users = super().get_queryset(request)
        if not request.user.is_superuser:
            return users.filter(is_staff=False, is_superuser=False)

        return users

    def get_fieldsets(self, request, obj=None):
        if obj is not None and not request.user.is_superuser:
            return ((None, {"fields": ("email", "is_active")}),)

        return super().get_fieldsets(request, obj)

    def get_readonly_fields(self, request, obj=None):
        if obj is not None and not request.user.is_superuser:
            return ("email",)

        return ()

    def has_change_permission(self, request, obj=None):
        if obj is not None and (obj.is_staff or obj.is_superuser) and not request.user.is_superuser:
            return False

        return super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False

    def user_change_password(self, request, id, form_url=""):
        if not request.user.is_superuser:
            raise PermissionDenied

        return super().user_change_password(request, id, form_url)


admin.site.unregister(Group)
