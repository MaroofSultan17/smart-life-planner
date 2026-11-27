import re

# ISO 4217 minor units, verified against the SIX list published 2026-09-17.
CURRENCY_MINOR_DIGITS = {"PKR": 2, "USD": 2, "EUR": 2, "GBP": 2, "AED": 2, "SAR": 2}


def parse_amount(value: str, currency: str = "PKR") -> int:
    """Parse plain decimal text exactly; the caller owns allowed signs and amount limits."""
    if not isinstance(currency, str) or currency not in CURRENCY_MINOR_DIGITS:
        raise ValueError("Choose a supported currency.")
    if not isinstance(value, str):
        raise ValueError("Enter an amount as plain decimal text.")
    digits = CURRENCY_MINOR_DIGITS[currency]
    match = re.fullmatch(rf"(-?)([0-9]+)(?:\.([0-9]{{1,{digits}}}))?", value.strip())
    if match is None:
        raise ValueError("Use a plain amount with up to two decimal places, such as 1234.50.")
    fraction = (match.group(3) or "").ljust(digits, "0")
    amount_minor = int(match.group(2)) * 10**digits + int(fraction)
    if match.group(1):
        amount_minor = -amount_minor

    return amount_minor


def format_money(amount_minor: int, currency: str = "PKR") -> str:
    """Display exact minor units with the code, grouping and fixed fractional digits."""
    if not isinstance(currency, str) or currency not in CURRENCY_MINOR_DIGITS:
        raise ValueError("Choose a supported currency.")
    if type(amount_minor) is not int:
        raise ValueError("Money must use integer minor units.")
    digits = CURRENCY_MINOR_DIGITS[currency]
    whole, fraction = divmod(abs(amount_minor), 10**digits)
    sign = "-" if amount_minor < 0 else ""

    return f"{sign}{currency} {whole:,}.{fraction:0{digits}d}"


def format_percent(basis_points):
    """1234 -> '12.34%'; None -> 'n/a' (no funds to compare against)."""
    if basis_points is None:
        return "n/a"
    sign = "-" if basis_points < 0 else ""
    whole, rest = divmod(abs(basis_points), 100)
    return f"{sign}{whole}.{rest:02d}%"
