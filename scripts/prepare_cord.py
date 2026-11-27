"""Unpack the CORD-v2 test split (CC-BY-4.0, https://huggingface.co/datasets/naver-clova-ix/cord-v2)
into images plus a labels CSV that `receipt2claim eval` can score.

CORD labels the printed total of each receipt (gt_parse.total.total_price). Store name and date
are masked in CORD, so only `total` is scored on this set.

    uv run --with pyarrow python scripts/prepare_cord.py data/cord/test.parquet data/cord
"""

import csv
import io
import json
import re
import sys
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image


def parse_amount(text: str) -> int | None:
    """CORD totals are Indonesian rupiah written like '45,500', '45.500', 'Rp. 45.500',
    and a few with cents: '63,000.00', '9.500,00', '365000.00'. Drop a trailing
    two-digit cents part, then every remaining dot or comma is a thousands separator.
    (Kept separate from the app's own parser on purpose, so a parser bug cannot make
    the labels and the predictions wrong in the same way.)"""
    text = re.sub(r"[.,]\d{2}\s*$", "", (text or "").strip())
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else None


def main(parquet: str, out: str) -> None:
    out_dir = Path(out)
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    table = pq.read_table(parquet).to_pylist()
    rows, skipped = [], 0
    for i, rec in enumerate(table):
        gt = json.loads(rec["ground_truth"])["gt_parse"]
        total = gt.get("total", {})
        if isinstance(total, list):
            total = total[0] if total else {}
        raw = total.get("total_price") if isinstance(total, dict) else None
        if isinstance(raw, list):
            raw = raw[0] if raw else None
        amount = parse_amount(raw) if isinstance(raw, str) else None
        if amount is None:
            skipped += 1
            continue
        name = f"cord-test-{i:03d}.jpg"
        Image.open(io.BytesIO(rec["image"]["bytes"])).convert("RGB").save(img_dir / name, quality=92)
        rows.append({"file": name, "vendor_name": "", "date": "", "total": amount, "category": "", "kind": "receipt",
                     "raw_total": raw})
    with open(out_dir / "labels.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} receipts with a printed total, {skipped} without; wrote {out_dir / 'labels.csv'}")
    for r in rows[:8]:
        print(f"  {r['file']}: {r['raw_total']!r} -> {r['total']}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
