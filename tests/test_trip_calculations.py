from dataclasses import replace

import pytest
from currency import CURRENCY_MINOR_DIGITS, format_money, parse_amount
from trips.calculations import CostDataMissing, TripInputError, TripRates, calculate_trip_estimate
from trips.optimizer import verdict

RATES = TripRates(
    transport_minor=100,
    room_minor=200,
    room_capacity=2,
    food_minor=10,
    activities_minor=20,
    other_minor=30,
)


def calculate(**changes):
    inputs = {
        "travellers": 5,
        "days": 4,
        "budget_minor": 10000,
        "rates": RATES,
        "destination_name": "Example destination",
    }
    inputs.update(changes)

    return calculate_trip_estimate(**inputs)


def test_approved_calculator_example_and_all_nights():
    quote = calculate()
    assert quote["rooms"] == 3
    assert [line["amount_minor"] for line in quote["lines"]] == [500, 1800, 200, 100, 30]
    assert (quote["subtotal_minor"], quote["emergency_minor"], quote["total_minor"]) == (
        2630,
        263,
        2893,
    )
    assert quote["per_person_minor"] == 579
    assert len(quote["itinerary"]) == 4
    assert [day["overnight"] for day in quote["itinerary"]] == [True, True, True, False]


def test_emergency_ceil_and_day_trip_without_room_rates():
    rates = TripRates(transport_minor=101, food_minor=0, activities_minor=0, other_minor=0)
    quote = calculate(travellers=1, days=1, rates=rates)
    assert (quote["subtotal_minor"], quote["emergency_minor"], quote["total_minor"]) == (
        101,
        11,
        112,
    )
    assert quote["rooms"] == quote["nights"] == 0
    assert quote["lines"][1]["amount_minor"] == 0
    assert quote["lines"][1]["unit_amount_minor"] is None
    assert not quote["itinerary"][0]["overnight"]
    assert "return" in quote["itinerary"][0]["title"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("travellers", 0),
        ("travellers", 51),
        ("travellers", True),
        ("days", 0),
        ("days", 31),
        ("days", 1.5),
        ("budget_minor", 0),
        ("budget_minor", -100),
        ("travellers", "five"),
        ("budget_minor", 1000000001),
        ("budget_minor", "100"),
        ("currency", "USD"),
    ],
)
def test_calculator_validates_its_own_boundary(field, value):
    with pytest.raises(TripInputError):
        calculate(**{field: value})


# Hand-worked expected totals; base plan is 5 travellers, 4 days -> 2893 (see test above).
@pytest.mark.parametrize(
    ("changes", "rooms", "total"),
    [
        ({"travellers": 6}, 3, 3069),
        ({"days": 2}, 3, 1463),
        ({"travellers": 2, "days": 3}, 1, 803),
        ({"travellers": 1, "days": 1}, 0, 176),
        ({"rates": replace(RATES, room_capacity=5)}, 1, 1573),
        ({"budget_minor": 500}, 3, 2893),
    ],
)
def test_changing_trip_parameters_recalculates_every_affected_cost(changes, rooms, total):
    quote = calculate(**changes)
    assert (quote["rooms"], quote["total_minor"]) == (rooms, total)
    assert quote["subtotal_minor"] == sum(line["amount_minor"] for line in quote["lines"])


@pytest.mark.parametrize(
    ("budget_minor", "expected"),
    [(2893, "exact"), (2893 - 100, "over"), (2893 + 100, "within")],
)
def test_budget_boundaries_at_pkr_1_around_the_real_total(budget_minor, expected):
    quote = calculate(budget_minor=budget_minor)
    assert verdict(quote["total_minor"], budget_minor) == expected


def test_one_person_day_trip_is_affordable_at_its_exact_cost():
    quote = calculate(travellers=1, days=1, budget_minor=176)
    assert quote["per_person_minor"] == quote["total_minor"] == 176
    assert verdict(quote["total_minor"], 176) == "exact"


@pytest.mark.parametrize(
    "rates",
    [
        replace(RATES, food_minor=-1),
        replace(RATES, transport_minor=None),
        replace(RATES, room_capacity=0),
        replace(RATES, room_minor=None),
        replace(RATES, room_capacity=51),
    ],
)
def test_bad_required_catalogue_data_never_becomes_zero(rates):
    with pytest.raises(CostDataMissing):
        calculate(rates=rates)


def test_upper_quantity_bound_and_explicit_zero_rates_remain_exact():
    quote = calculate(travellers=50, days=30, budget_minor=1000000000)
    assert quote["nights"] == 29 and quote["rooms"] == 25
    assert type(quote["total_minor"]) is int
    zero = calculate(days=1, rates=TripRates(0, 0, 0, 0))
    assert zero["total_minor"] == 0


@pytest.mark.parametrize(
    "text,minor",
    [
        ("0.01", 1),
        ("1234.50", 123450),
        ("10", 1000),
        ("10.5", 1050),
        ("-25.50", -2550),
        ("-0.00", 0),
    ],
)
def test_exact_plain_decimal_parsing(text, minor):
    assert parse_amount(text) == minor


@pytest.mark.parametrize(
    "value",
    ["abc", "-", "1e3", "1,000", "0.001", "NaN", "Infinity", ".50", "1.", "", 0.1, True, None],
)
def test_money_rejects_non_plain_or_inexact_values(value):
    with pytest.raises(ValueError):
        parse_amount(value)


@pytest.mark.parametrize("code", CURRENCY_MINOR_DIGITS)
def test_fixed_display_uses_verified_currency_precision(code):
    assert format_money(123450, code) == f"{code} 1,234.50"
    assert format_money(-2550, code) == f"-{code} 25.50"
    assert format_money(0, code) == f"{code} 0.00"


def test_money_sum_is_exact_and_invalid_currency_or_float_is_rejected():
    assert format_money(parse_amount("0.10") + parse_amount("0.20")) == "PKR 0.30"
    for code in ("XXX", "pkr", None, []):
        with pytest.raises(ValueError):
            parse_amount("10", code)
    for value in (0.1, True):
        with pytest.raises(ValueError):
            format_money(value)
