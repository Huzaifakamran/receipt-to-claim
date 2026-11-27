"""Turn an amount as printed ("Rs. 1,250/-", "TOTAL 31.000", "9.500,00") into a number.

The model is good at copying the total line and less reliable at converting it: on CORD it
copied "TOTAL 31.000" correctly and then answered 31.0. So the conversion is done here, in
plain code, from the copied text."""

from __future__ import annotations

import re

NUMBER = re.compile(r"\d[\d.,]*\d|\d")


def parse_number(token: str) -> float | None:
    token = token.strip(".,")
    if not token:
        return None
    dots, commas = token.count("."), token.count(",")
    if dots and commas:
        # The separator that appears last is the decimal one: 63,000.00 or 9.500,00.
        decimal = "." if token.rfind(".") > token.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        token = token.replace(thousands, "").replace(decimal, ".")
    elif dots or commas:
        sep = "." if dots else ","
        whole, _, frac = token.rpartition(sep)
        if token.count(sep) > 1 or (len(frac) == 3 and whole not in {"", "0"}):
            token = token.replace(sep, "")  # thousands: 1,250  31.000  1,234,567
        else:
            token = whole.replace(sep, "") + "." + frac  # decimal: 997.50  4.5
    try:
        return float(token)
    except ValueError:
        return None


def parse_written_amount(text: str | None) -> float | None:
    """The last number in the copied total line is the amount: 'TOTAL (Qty=4.00) 240.000' -> 240000."""
    if not text:
        return None
    tokens = NUMBER.findall(text)
    return parse_number(tokens[-1]) if tokens else None
