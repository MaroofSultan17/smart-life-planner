import logging
from smtplib import SMTPException

from currency import CURRENCY_MINOR_DIGITS
from django import forms
from django.contrib.auth.forms import (
    AdminPasswordChangeForm,
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.contrib.auth.password_validation import (
    MinimumLengthValidator,
    get_default_password_validators,
)
from django.core.mail import EmailMultiAlternatives
from django.core.validators import MaxLengthValidator
from django.template.loader import render_to_string

from accounts.models import User


def configure_fields(form):
    minimum_length = next(
        (
            validator.min_length
            for validator in get_default_password_validators()
            if isinstance(validator, MinimumLengthValidator)
        ),
        None,
    )
    for name, field in form.fields.items():
        field.widget.attrs.pop("autofocus", None)
        field.widget.attrs["class"] = "form-control"
        if isinstance(field.widget, forms.EmailInput):
            field.widget.attrs.update({"spellcheck": "false", "autocapitalize": "none"})
        if isinstance(field.widget, forms.PasswordInput):
            field.validators.append(MaxLengthValidator(128))
            field.widget.attrs["maxlength"] = 128
            if field.widget.attrs.get("autocomplete") == "new-password" and minimum_length:
                field.widget.attrs["minlength"] = minimum_length
            if name in {"password2", "new_password2"}:
                field.widget.attrs["data-password-match"] = form[name[:-1] + "1"].auto_id


class SignupForm(UserCreationForm):
    email = forms.EmailField(
        max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("email",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")

        return email


class LoginForm(AuthenticationForm):
    username = forms.EmailField(
        label="Email", max_length=254, widget=forms.EmailInput(attrs={"autocomplete": "email"})
    )
    error_messages = {
        "invalid_login": "Email or password is wrong",
        "inactive": "Email or password is wrong",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)

    def clean_username(self):
        return self.cleaned_data["username"].lower()


class AccountPasswordChangeForm(PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)


class AccountPasswordResetForm(PasswordResetForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)

    def clean_email(self):
        return self.cleaned_data["email"].lower()

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        message = EmailMultiAlternatives(
            "".join(render_to_string(subject_template_name, context).splitlines()),
            render_to_string(email_template_name, context),
            from_email,
            [to_email],
        )
        if html_email_template_name:
            message.attach_alternative(
                render_to_string(html_email_template_name, context), "text/html"
            )
        try:
            message.send()
        except SMTPException, OSError:
            # Keep the response private; SMTP exceptions can contain recipient addresses.
            logging.getLogger(__name__).error("Password reset email delivery failed; check SMTP.")


class AccountSetPasswordForm(SetPasswordForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)


class AccountAdminPasswordChangeForm(AdminPasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        configure_fields(self)


class CurrencyPreferenceForm(forms.Form):
    preferred_currency = forms.ChoiceField(
        choices=[(code, code) for code in CURRENCY_MINOR_DIGITS],
        label="Currency for new money records",
        widget=forms.Select(attrs={"class": "form-select"}),
        help_text=(
            "Existing records keep their currency. Funds stay separate; no conversion. Trips "
            "remain PKR."
        ),
    )
