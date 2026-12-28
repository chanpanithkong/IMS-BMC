"""Currency precision (FR-026, NFR-023): USD in cents, KHR in whole riel. Decimal everywhere, text in JSON."""
from decimal import ROUND_HALF_UP, Decimal

from app.core.exceptions import unprocessable

UNITS = {"USD": Decimal("0.01"), "KHR": Decimal("1")}
DENOMINATIONS = {
    "USD": ("100", "50", "20", "10", "5", "2", "1", "0.50", "0.25", "0.10", "0.05", "0.01"),
    "KHR": ("200000", "100000", "50000", "30000", "20000", "15000", "10000", "5000", "2000", "1000", "500", "200", "100", "50"),
}
ZERO = Decimal("0")


def check_currency(currency: str) -> str:
    if currency not in UNITS:
        raise unprocessable("UNSUPPORTED_CURRENCY", "Use USD or KHR", "សូមប្រើ USD ឬ KHR")
    return currency


def round_money(value: Decimal, currency: str) -> Decimal:
    return Decimal(value).quantize(UNITS[currency], rounding=ROUND_HALF_UP)


def exact(value: Decimal, currency: str, field: str = "amount", minimum: Decimal = ZERO, positive: bool = False) -> Decimal:
    """Refuse an amount that the currency cannot hold, instead of rounding it silently."""
    check_currency(currency)
    if not value.is_finite() or value != value.quantize(UNITS[currency]) or value < minimum or (positive and value <= 0) or value >= Decimal("1e13"):
        raise unprocessable("INVALID_AMOUNT", f"{field}: enter a valid {currency} amount", f"{field}៖ ចំនួនទឹកប្រាក់ {currency} មិនត្រឹមត្រូវ",
                            [{"field": field, "currency": currency, "smallest_unit": str(UNITS[currency])}])
    return value.quantize(UNITS[currency])


def text(value: Decimal | None, currency: str) -> str | None:
    return None if value is None else str(round_money(value, currency))


def label(value: Decimal | str | None, currency: str) -> str:
    amount = round_money(Decimal(value or 0), currency)
    return f"USD {amount:,.2f}" if currency == "USD" else f"KHR {amount:,.0f}"
