from currency import format_money
from django import template

register = template.Library()


@register.filter
def money(value, currency="PKR"):
    return format_money(value, currency)
