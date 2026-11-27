"""Score the extractor against hand-checked labels.

labels CSV columns: file, vendor_name, date, total, category, kind
- A blank cell means that field is not scored for that image.
- 'a|b' in a cell accepts either value.
- kind 'prescription' marks a page with no amount on it (prescription, OPD token). The right
  behaviour there is to not invent a total: is_receipt false or total null."""

from __future__ import annotations

import csv
import json
import statistics
import time
from difflib import SequenceMatcher
from pathlib import Path

import httpx

from .checks import norm
from .extract import MODEL, TIMEOUT_S, extract

FIELDS = ("vendor_name", "date", "total", "category")


def vendor_match(pred: str | None, gold: str) -> bool:
    p, g = norm(pred), norm(gold)
    if not p:
        return False
    return p == g or (len(g) >= 4 and (g in p or p in g)) or SequenceMatcher(None, p, g).ratio() >= 0.8


def field_match(name: str, pred, gold: str) -> bool:
    return any(_match_one(name, pred, g.strip()) for g in gold.split("|"))


def _match_one(name: str, pred, gold: str) -> bool:
    if name == "vendor_name":
        return vendor_match(pred, gold)
    if name == "total":
        try:
            return pred is not None and abs(float(pred) - float(gold.replace(",", ""))) <= 0.5
        except ValueError:
            return False
    return str(pred or "").strip().lower() == gold.lower()


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def run(folder: str | Path, labels_csv: str | Path, out_dir: str | Path, model: str = MODEL) -> dict:
    folder, out_dir = Path(folder), Path(out_dir)
    (out_dir / "raw").mkdir(parents=True, exist_ok=True)
    with open(labels_csv, newline="", encoding="utf-8-sig") as f:
        labels = list(csv.DictReader(f))

    per_file, seconds, tok_s = [], [], []
    hits = {k: 0 for k in FIELDS}
    counts = {k: 0 for k in FIELDS}
    failures = 0
    no_amount = {"correct": 0, "labeled": 0}
    start = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT_S) as client:
        # Warm-up call so model load time is not charged to the first receipt.
        extract(folder / labels[0]["file"], model=model, client=client)
        for n, row in enumerate(labels, start=1):
            ex = extract(folder / row["file"], model=model, client=client)
            seconds.append(ex.seconds)
            if ex.stats.get("eval_count") and ex.stats.get("eval_duration"):
                tok_s.append(ex.stats["eval_count"] / (ex.stats["eval_duration"] / 1e9))
            (out_dir / "raw" / f"{Path(row['file']).stem}.json").write_text(
                ex.raw or json.dumps({"error": ex.error}), encoding="utf-8"
            )
            result = {"file": row["file"], "seconds": round(ex.seconds, 2), "error": ex.error or ""}
            pred = ex.receipt.model_dump() if ex.receipt else {}
            if not ex.receipt:
                failures += 1
            kind = (row.get("kind") or "receipt").strip().lower()
            result["kind"] = kind
            if kind != "receipt":
                r = ex.receipt
                ok = r is not None and (not r.is_receipt or r.total is None)
                no_amount["labeled"] += 1
                no_amount["correct"] += ok
                result["no_amount_ok"] = int(ok)
                result["total_pred"] = r.total if r else None
                per_file.append(result)
                print(f"[{n}/{len(labels)}] {row['file']} ({kind}): {ex.seconds:.1f}s {'ok' if ok else 'INVENTED TOTAL'}")
                continue
            for k in FIELDS:
                gold = (row.get(k) or "").strip()
                result[f"{k}_gold"] = gold
                result[f"{k}_pred"] = pred.get(k)
                if gold:
                    counts[k] += 1
                    ok = bool(ex.receipt) and field_match(k, pred.get(k), gold)
                    hits[k] += ok
                    result[f"{k}_ok"] = int(ok)
            per_file.append(result)
            print(f"[{n}/{len(labels)}] {row['file']}: {ex.seconds:.1f}s {'ERROR ' + ex.error if ex.error else ''}")

    with open(out_dir / "per_receipt.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=sorted({k for r in per_file for k in r}, key=lambda k: (k != "file", k)))
        writer.writeheader()
        writer.writerows(per_file)

    summary = {
        "model": model,
        "receipts": len(labels),
        "json_failures": failures,
        "accuracy": {k: {"correct": hits[k], "labeled": counts[k], "pct": round(100 * hits[k] / counts[k], 1)}
                     for k in FIELDS if counts[k]},
        "no_amount_pages_left_blank": no_amount if no_amount["labeled"] else None,
        "seconds_per_receipt": {"mean": round(statistics.mean(seconds), 2), "p50": round(percentile(seconds, 0.5), 2),
                                "p95": round(percentile(seconds, 0.95), 2)},
        "decode_tokens_per_s": round(statistics.mean(tok_s), 1) if tok_s else None,
        "wall_seconds": round(time.perf_counter() - start, 1),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    lines = [f"Model: `{model}`, {len(labels)} receipts, {failures} unreadable outputs.", "",
             "| Field | Correct | Labeled | Accuracy |", "| --- | ---: | ---: | ---: |"]
    lines += [f"| {k} | {v['correct']} | {v['labeled']} | {v['pct']}% |" for k, v in summary["accuracy"].items()]
    if no_amount["labeled"]:
        lines.append(f"| no invented total on prescription pages | {no_amount['correct']} | {no_amount['labeled']} | "
                     f"{round(100 * no_amount['correct'] / no_amount['labeled'], 1)}% |")
    s = summary["seconds_per_receipt"]
    lines += ["", f"Seconds per receipt: mean {s['mean']}, p50 {s['p50']}, p95 {s['p95']}. "
              f"Decode speed: {summary['decode_tokens_per_s']} tokens/s."]
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return summary
