from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from unfold.admin import ModelAdmin
from unfold.contrib.filters.admin import BooleanRadioFilter
from unfold.decorators import display
from unfold.forms import UserChangeForm
from unfold.widgets import INPUT_CLASSES

from accounts.forms import AccountAdminPasswordChangeForm, SignupForm
from accounts.models import User


def unfold_inputs(form):
    for field in form.fields.values():
        field.widget.attrs["class"] = " ".join(INPUT_CLASSES)


class AdminSignupForm(SignupForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        unfold_inputs(self)


class AdminPasswordForm(AccountAdminPasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        unfold_inputs(self)


@admin.register(User)
class AccountAdmin(UserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = AdminSignupForm
    change_password_form = AdminPasswordForm
    list_display = ("email", "role", "status", "last_login")
    list_filter = (("is_active", BooleanRadioFilter), ("is_staff", BooleanRadioFilter))
    list_filter_submit = True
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

    @display(
        description="Role",
        label={"Superuser": "danger", "Staff": "warning", "Planner": "info"},
    )
    def role(self, obj):
        return "Superuser" if obj.is_superuser else "Staff" if obj.is_staff else "Planner"

    @display(description="Status", label={"Active": "success", "Disabled": "danger"})
    def status(self, obj):
        return "Active" if obj.is_active else "Disabled"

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
