"""Turn extracted receipts into claim rows, and rows into an Excel claim sheet or CSV.
Rows are plain dicts so the web app can let a person edit them before export."""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .checks import duplicate_flags, flags_for
from .extract import Extraction
from .schema import CATEGORY_LABELS

COLUMNS = [
    "No.",
    "File",
    "Date",
    "Vendor",
    "City",
    "Receipt no.",
    "FBR invoice no.",
    "Category",
    "Patient / customer",
    "Items",
    "Total as written",
    "Amount",
    "Currency",
    "Needs review",
]
AMOUNT_COL = COLUMNS.index("Amount") + 1
CATEGORY_COL = COLUMNS.index("Category") + 1
REVIEW_COL = COLUMNS.index("Needs review") + 1


def build_rows(files: list[str | Path], extractions: list[Extraction]) -> list[dict]:
    dupes = duplicate_flags([e.receipt for e in extractions])
    rows = []
    for i, (file, ex) in enumerate(zip(files, extractions)):
        name = Path(file).name
        r = ex.receipt
        if r is None:
            rows.append({**{c: "" for c in COLUMNS}, "No.": i + 1, "File": name, "Needs review": f"could not read: {ex.error}"})
            continue
        flags = flags_for(r)
        if i in dupes:
            flags.append(dupes[i])
        items = "; ".join(
            f"{it.description} {it.amount:,.0f}" if it.amount is not None else it.description for it in r.items
        )
        rows.append(
            {
                "No.": i + 1,
                "File": name,
                "Date": r.date or "",
                "Vendor": r.vendor_name or "",
                "City": r.vendor_city or "",
                "Receipt no.": r.receipt_number or "",
                "FBR invoice no.": r.fbr_invoice_number or "",
                "Category": CATEGORY_LABELS.get(r.category, r.category),
                "Patient / customer": r.customer_name or "",
                "Items": items,
                "Total as written": r.total_as_written or "",
                "Amount": r.total if r.total is not None else "",
                "Currency": r.currency or "",
                "Needs review": "; ".join(flags),
            }
        )
    return rows


def to_amount(value) -> float | None:
    if value is None or value == "":
        return None
    try:
        amount = float(str(value).replace(",", ""))
    except ValueError:
        return None
    return None if math.isnan(amount) else amount


def clean(value) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value)


def category_totals(rows: Iterable[dict]) -> dict[str, tuple[int, float]]:
    totals: dict[str, list] = defaultdict(lambda: [0, 0.0])
    for row in rows:
        amount = to_amount(row.get("Amount"))
        if amount is None:
            continue
        key = clean(row.get("Category")) or "Uncategorised"
        totals[key][0] += 1
        totals[key][1] += amount
    return {k: (n, t) for k, (n, t) in sorted(totals.items(), key=lambda kv: -kv[1][1])}


def summary_markdown(rows: list[dict], seconds: float | None = None, model: str | None = None) -> str:
    amounts = [a for a in (to_amount(r.get("Amount")) for r in rows) if a is not None]
    review = [r for r in rows if clean(r.get("Needs review"))]
    needs = "needs" if len(review) == 1 else "need"
    lines = [f"**{len(rows)} receipts, claim total Rs {sum(amounts):,.0f}.** {len(review)} {needs} a human look."]
    if seconds is not None:
        per = seconds / max(len(rows), 1)
        lines.append(f"Read in {seconds:.0f} s ({per:.1f} s per receipt) by `{model}` on this machine. Nothing left it.")
    by_cat = category_totals(rows)
    if by_cat:
        lines += ["", "| Category | Receipts | Amount |", "| --- | ---: | ---: |"]
        lines += [f"| {k} | {n} | {t:,.0f} |" for k, (n, t) in by_cat.items()]
    return "\n".join(lines)


def write_csv(rows: list[dict], path: str | Path) -> Path:
    path = Path(path)
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow({c: clean(row.get(c)) for c in COLUMNS})
    return path


def write_xlsx(
    rows: list[dict],
    path: str | Path,
    employee: str = "",
    employee_id: str = "",
    model: str = "",
) -> Path:
    path = Path(path)
    wb = Workbook()
    ws = wb.active
    ws.title = "Claim"
    bold = Font(bold=True)
    header_fill = PatternFill("solid", fgColor="1F4E78")
    review_fill = PatternFill("solid", fgColor="FFF2CC")

    ws["A1"] = "Expense / medical claim"
    ws["A1"].font = Font(bold=True, size=14)
    meta = [
        ("Employee", employee),
        ("Employee ID", employee_id),
        ("Prepared on", date.today().isoformat()),
        ("Read by", f"{model} (local, via Ollama). Rows marked 'Needs review' must be checked against the receipt."),
    ]
    for i, (label, value) in enumerate(meta, start=2):
        ws.cell(row=i, column=1, value=label).font = bold
        ws.cell(row=i, column=2, value=value)

    header_row = len(meta) + 3
    for col, name in enumerate(COLUMNS, start=1):
        cell = ws.cell(row=header_row, column=col, value=name)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    first = header_row + 1
    for r_i, row in enumerate(rows, start=first):
        for col, name in enumerate(COLUMNS, start=1):
            value = to_amount(row.get(name)) if name == "Amount" else clean(row.get(name))
            if name == "No." and value:
                value = int(float(value))
            cell = ws.cell(row=r_i, column=col, value=value)
            if name == "Amount":
                cell.number_format = "#,##0.00"
            if name == "Items":
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        if clean(row.get("Needs review")):
            for col in range(1, len(COLUMNS) + 1):
                ws.cell(row=r_i, column=col).fill = review_fill
    last = first + max(len(rows), 1) - 1

    total_row = last + 2
    amount_letter = get_column_letter(AMOUNT_COL)
    ws.cell(row=total_row, column=AMOUNT_COL - 1, value="Total").font = bold
    total = ws.cell(row=total_row, column=AMOUNT_COL, value=f"=SUM({amount_letter}{first}:{amount_letter}{last})")
    total.font = bold
    total.number_format = "#,##0.00"

    widths = {"No.": 5, "File": 22, "Date": 12, "Vendor": 28, "City": 12, "Receipt no.": 14, "FBR invoice no.": 22,
              "Category": 22, "Patient / customer": 20, "Items": 50, "Total as written": 20, "Amount": 14, "Currency": 9, "Needs review": 36}
    for col, name in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = widths[name]
    ws.freeze_panes = ws.cell(row=first, column=1)

    by_cat = wb.create_sheet("By category")
    cat_letter = get_column_letter(CATEGORY_COL)
    for col, name in enumerate(["Category", "Receipts", "Amount"], start=1):
        c = by_cat.cell(row=1, column=col, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill
    cats = list(category_totals(rows))
    for i, cat in enumerate(cats, start=2):
        by_cat.cell(row=i, column=1, value=cat)
        by_cat.cell(row=i, column=2, value=f"=COUNTIF(Claim!{cat_letter}{first}:{cat_letter}{last},A{i})")
        amt = by_cat.cell(
            row=i,
            column=3,
            value=f"=SUMIF(Claim!{cat_letter}{first}:{cat_letter}{last},A{i},Claim!{amount_letter}{first}:{amount_letter}{last})",
        )
        amt.number_format = "#,##0.00"
    end = len(cats) + 1
    by_cat.cell(row=end + 1, column=1, value="Total").font = bold
    grand = by_cat.cell(row=end + 1, column=3, value=f"=SUM(C2:C{max(end, 2)})")
    grand.font = bold
    grand.number_format = "#,##0.00"
    by_cat.column_dimensions["A"].width = 26
    by_cat.column_dimensions["B"].width = 10
    by_cat.column_dimensions["C"].width = 14

    wb.save(path)
    return path
