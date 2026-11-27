"""Command line: start the app, build a claim sheet from a folder, or score accuracy."""

from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path

import httpx

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def cmd_sheet(a: argparse.Namespace) -> None:
    from .extract import MODEL, TIMEOUT_S, extract
    from .sheet import build_rows, summary_markdown, write_csv, write_xlsx

    files = sorted(p for p in Path(a.folder).iterdir() if p.suffix.lower() in IMAGE_EXTS)
    if not files:
        raise SystemExit(f"No images in {a.folder}")
    results = []
    start = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT_S) as client:
        for i, f in enumerate(files, start=1):
            ex = extract(f, client=client)
            print(f"[{i}/{len(files)}] {f.name}: {ex.seconds:.1f}s {'ERROR ' + ex.error if ex.error else ''}")
            results.append(ex)
    rows = build_rows(files, results)
    out = Path(a.out)
    write_xlsx(rows, out, a.employee, a.employee_id, MODEL)
    write_csv(rows, out.with_suffix(".csv"))
    print(summary_markdown(rows, time.perf_counter() - start, MODEL))
    print(f"\nWrote {out} and {out.with_suffix('.csv')}")


def cmd_eval(a: argparse.Namespace) -> None:
    from .evaluate import run

    out = a.out or f"runs/eval-{datetime.now():%Y%m%d-%H%M}"
    run(a.folder, a.labels, out)
    print(f"\nWrote {out}/summary.md and {out}/per_receipt.csv")


def cmd_ui(a: argparse.Namespace) -> None:
    from .app import main as launch

    launch(a.port, open_browser=not a.no_browser)


def main() -> None:
    p = argparse.ArgumentParser(prog="receipt2claim", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    ui = sub.add_parser("ui", help="Start the web app in your browser")
    ui.add_argument("--port", type=int, default=None)
    ui.add_argument("--no-browser", action="store_true", help="Do not open a browser tab")
    ui.set_defaults(func=cmd_ui)

    sheet = sub.add_parser("sheet", help="Read every image in a folder and write a claim sheet")
    sheet.add_argument("folder")
    sheet.add_argument("--out", default="claim.xlsx")
    sheet.add_argument("--employee", default="")
    sheet.add_argument("--employee-id", default="")
    sheet.set_defaults(func=cmd_sheet)

    ev = sub.add_parser("eval", help="Score extraction against a labels CSV")
    ev.add_argument("folder", help="Folder with the receipt images named in the labels CSV")
    ev.add_argument("--labels", required=True)
    ev.add_argument("--out", default=None, help="Output folder (default runs/eval-<time>)")
    ev.set_defaults(func=cmd_eval)

    a = p.parse_args()
    a.func(a)


if __name__ == "__main__":
    main()
