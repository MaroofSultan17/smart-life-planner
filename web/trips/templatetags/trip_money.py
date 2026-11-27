from currency import format_money, format_percent
from django import template

register = template.Library()


@register.filter
def money(value, currency="PKR"):
    return format_money(value, currency)


@register.filter
def percent(basis_points):
    return format_percent(basis_points)


@register.simple_tag
def budget_meter(total_minor, budget_minor):
    """Bar geometry for total vs budget: fill share and, when over, where the budget ends."""
    if total_minor <= budget_minor:
        return {"fill": total_minor / budget_minor, "marker": None, "over": False}

    return {"fill": 1, "marker": round(budget_minor / total_minor * 100, 2), "over": True}
