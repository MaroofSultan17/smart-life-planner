import calendar
import unicodedata
from datetime import date
from uuid import UUID

MAX_AMOUNT_MINOR = 1_000_000_000
MAX_BALANCE_MINOR = 100_000_000_000_000
MAX_CATEGORIES = 200
SOURCES = (("salary", "Salary"), ("freelance", "Freelance"), ("other", "Other"))


class MoneyInputError(Exception):
    def __init__(self, fields):
        self.fields = fields
        super().__init__("Check the submitted values.")


class MoneyConflict(Exception):
    pass


def amount(value, field, *, positive=False):
    if type(value) is not int or not int(positive) <= value <= MAX_AMOUNT_MINOR:
        raise MoneyInputError({field: "Enter an amount within the permitted range."})
    return value


def category_name(value):
    if not isinstance(value, str):
        raise MoneyInputError({"name": "Enter a category name."})
    name = " ".join(unicodedata.normalize("NFKC", value).split())
    if not 1 <= len(name) <= 60 or not any(character.isalnum() for character in name):
        raise MoneyInputError({"name": "Use 1–60 characters including a letter or digit."})
    return name, name.casefold()


def validate_date(value, field, *, today, future=False):
    upper = date(2100, 12, 31) if future else today
    if type(value) is not date or not date(1900, 1, 1) <= value <= upper:
        raise MoneyInputError({field: "Choose a valid date within the permitted history."})


def validate_token(value):
    if not isinstance(value, UUID):
        raise MoneyInputError({"save_token": "Reload this form before saving."})


def check_revision(record, revision):
    if type(revision) is not int or record.revision != revision:
        raise MoneyConflict("This record changed elsewhere. Reload and review before saving.")


def month_end(month):
    return month.replace(day=calendar.monthrange(month.year, month.month)[1])
