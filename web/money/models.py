from currency import CURRENCY_MINOR_DIGITS
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from money.rules import MAX_AMOUNT_MINOR, SOURCES, MoneyInputError, category_name, month_end


class OpeningBalance(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3, default="PKR")
    start_date = models.DateField()
    amount_minor = models.PositiveBigIntegerField()
    revision = models.PositiveIntegerField(default=1)
    create_token = models.UUIDField(editable=False)
    last_save_token = models.UUIDField(editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "currency"], name="money_opening_owner_currency"
            ),
            models.CheckConstraint(
                condition=models.Q(currency__in=list(CURRENCY_MINOR_DIGITS)),
                name="money_opening_currency",
            ),
            models.CheckConstraint(
                condition=models.Q(amount_minor__lte=MAX_AMOUNT_MINOR),
                name="money_opening_amount_max",
            ),
        ]


class Income(models.Model):
    funds = models.ForeignKey(OpeningBalance, on_delete=models.PROTECT, related_name="income")
    amount_minor = models.PositiveBigIntegerField()
    received_date = models.DateField()
    source = models.CharField(max_length=16, choices=SOURCES)
    create_token = models.UUIDField(editable=False)

    class Meta:
        ordering = ("-received_date", "-pk")
        indexes = [
            models.Index(fields=["funds", "received_date", "id"], name="money_income_history")
        ]
        constraints = [
            models.UniqueConstraint(fields=["funds", "create_token"], name="money_income_replay"),
            models.CheckConstraint(
                condition=models.Q(amount_minor__gte=1, amount_minor__lte=MAX_AMOUNT_MINOR),
                name="money_income_amount_range",
            ),
            models.CheckConstraint(
                condition=models.Q(source__in=[item[0] for item in SOURCES]),
                name="money_income_source",
            ),
        ]


BUDGET_TYPES = (
    ("general", "General"),
    ("home_kitchen", "Home & Kitchen"),
    ("personal_finance", "Personal Finance"),
)


class CategoryTemplate(models.Model):
    budget_type = models.CharField(max_length=20, choices=BUDGET_TYPES, default="general")
    name = models.CharField(max_length=60)
    normalized_name = models.CharField(max_length=120, editable=False)
    active = models.BooleanField(default=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("budget_type", "sort_order", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=["budget_type", "normalized_name"], name="money_template_type_name"
            ),
            models.CheckConstraint(
                condition=models.Q(budget_type__in=[code for code, _ in BUDGET_TYPES]),
                name="money_template_type",
            ),
        ]

    def clean(self):
        try:
            self.name, self.normalized_name = category_name(self.name)
        except MoneyInputError as exc:
            raise ValidationError(exc.fields) from exc
        if (
            CategoryTemplate.objects.exclude(pk=self.pk)
            .filter(budget_type=self.budget_type, normalized_name=self.normalized_name)
            .exists()
        ):
            raise ValidationError({"name": "This default category already exists."})

    def __str__(self):
        return self.name


class Budget(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3, default="PKR")
    budget_type = models.CharField(max_length=20, choices=BUDGET_TYPES, default="general")
    month = models.DateField()
    planned_limit_minor = models.PositiveBigIntegerField(null=True, blank=True)
    revision = models.PositiveIntegerField(default=1)
    allocation_plan = models.JSONField(default=dict, blank=True)
    create_token = models.UUIDField(editable=False)
    last_save_token = models.UUIDField(editable=False)

    class Meta:
        ordering = ("-month", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=["owner", "currency", "month"], name="money_budget_period"
            ),
            models.UniqueConstraint(fields=["owner", "create_token"], name="money_budget_replay"),
            models.CheckConstraint(
                condition=models.Q(currency__in=list(CURRENCY_MINOR_DIGITS)),
                name="money_budget_currency",
            ),
            models.CheckConstraint(condition=models.Q(month__day=1), name="money_budget_first_day"),
            models.CheckConstraint(
                condition=models.Q(budget_type__in=[code for code, _ in BUDGET_TYPES]),
                name="money_budget_type",
            ),
            models.CheckConstraint(
                condition=models.Q(planned_limit_minor__isnull=True)
                | models.Q(planned_limit_minor__lte=MAX_AMOUNT_MINOR),
                name="money_budget_limit_max",
            ),
        ]

    @property
    def ends_on(self):
        return month_end(self.month)


class Category(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.PROTECT, related_name="categories")
    name = models.CharField(max_length=60)
    normalized_name = models.CharField(max_length=120)
    planned_minor = models.PositiveBigIntegerField(default=0)
    create_token = models.UUIDField(editable=False)
    last_save_token = models.UUIDField(editable=False)

    class Meta:
        ordering = ("name", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=["budget", "normalized_name"], name="money_category_name"
            ),
            models.UniqueConstraint(
                fields=["budget", "create_token"], name="money_category_replay"
            ),
            models.CheckConstraint(
                condition=models.Q(planned_minor__lte=MAX_AMOUNT_MINOR),
                name="money_category_plan_max",
            ),
        ]


class Expense(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.PROTECT, related_name="expenses")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="expenses")
    amount_minor = models.PositiveBigIntegerField()
    spent_on = models.DateField()
    description = models.CharField(max_length=500, blank=True)
    revision = models.PositiveIntegerField(default=1)
    create_token = models.UUIDField(editable=False)
    last_save_token = models.UUIDField(editable=False)
    deleted_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        ordering = ("-spent_on", "-pk")
        indexes = [models.Index(fields=["budget", "spent_on", "id"], name="money_expense_history")]
        constraints = [
            models.UniqueConstraint(fields=["budget", "create_token"], name="money_expense_replay"),
            models.CheckConstraint(
                condition=models.Q(amount_minor__gte=1, amount_minor__lte=MAX_AMOUNT_MINOR),
                name="money_expense_amount_range",
            ),
        ]


class Refund(models.Model):
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, related_name="refunds")
    amount_minor = models.PositiveBigIntegerField()
    received_date = models.DateField()
    create_token = models.UUIDField(editable=False)

    class Meta:
        ordering = ("-received_date", "-pk")
        indexes = [
            models.Index(fields=["expense", "received_date", "id"], name="money_refund_history")
        ]
        constraints = [
            models.UniqueConstraint(fields=["expense", "create_token"], name="money_refund_replay"),
            models.CheckConstraint(
                condition=models.Q(amount_minor__gte=1, amount_minor__lte=MAX_AMOUNT_MINOR),
                name="money_refund_amount_range",
            ),
        ]
