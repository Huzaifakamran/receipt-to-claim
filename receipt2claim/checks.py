"""Rule checks that decide which rows a person must look at before the claim is filed.
The model reads; these rules never change a value, they only raise a flag."""

from __future__ import annotations

import os
import re
from datetime import date, datetime

from .schema import Receipt

MAX_AGE_DAYS = int(os.environ.get("CLAIM_MAX_AGE_DAYS", "90"))


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def flags_for(r: Receipt, today: date | None = None) -> list[str]:
    today = today or date.today()
    if not r.is_receipt:
        return ["not a receipt"]
    flags: list[str] = []
    if r.total is None or r.total <= 0:
        flags.append("total missing")
    if not r.vendor_name:
        flags.append("vendor missing")
    d = parse_date(r.date)
    if r.date is None:
        flags.append("date missing")
    elif d is None:
        flags.append(f"unreadable date {r.date!r}")
    elif d > today:
        flags.append("date in the future")
    elif (today - d).days > MAX_AGE_DAYS:
        flags.append(f"older than {MAX_AGE_DAYS} days")
    amounts = [i.amount for i in r.items if i.amount is not None]
    if r.total and amounts:
        items_sum = sum(amounts)
        targets = [t for t in (r.total, r.subtotal) if t]
        if all(abs(items_sum - t) > max(1.0, 0.01 * t) for t in targets):
            flags.append(f"items add up to {items_sum:,.0f}, not {r.total:,.0f}")
    if (
        r.total
        and r.subtotal
        and abs(r.subtotal - r.total) > max(1.0, 0.01 * r.total)
        and not r.discount
        and not r.tax
    ):
        flags.append(f"total {r.total:,.0f} differs from subtotal {r.subtotal:,.0f} with no discount or tax read")
    if r.currency and r.currency.upper() != "PKR":
        flags.append(f"currency {r.currency}")
    return flags


def duplicate_flags(receipts: list[Receipt | None]) -> dict[int, str]:
    """Index -> 'duplicate of #n' for receipts that repeat an earlier one in the batch."""
    seen: dict[tuple, int] = {}
    out: dict[int, str] = {}
    for i, r in enumerate(receipts):
        if r is None or not r.is_receipt:
            continue
        keys: list[tuple] = []
        if r.fbr_invoice_number:
            keys.append(("fbr", norm(r.fbr_invoice_number)))
        if r.receipt_number and r.vendor_name:
            keys.append(("number", norm(r.vendor_name), norm(r.receipt_number)))
        if r.total and r.date:
            keys.append(("amount", norm(r.vendor_name), r.date, round(r.total, 2)))
        for key in keys:
            if key in seen:
                out[i] = f"duplicate of #{seen[key] + 1}"
                break
        for key in keys:
            seen.setdefault(key, i)
    return out
