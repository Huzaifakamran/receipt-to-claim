"""Web app: drop receipt photos, check the rows, download the claim sheet."""

from __future__ import annotations

import os

# Keep the privacy promise literal: no usage analytics leave the machine either.
os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import tempfile  # noqa: E402
import time  # noqa: E402
from datetime import datetime  # noqa: E402
from pathlib import Path  # noqa: E402

import gradio as gr  # noqa: E402
import httpx  # noqa: E402
import pandas as pd  # noqa: E402

from .extract import MODEL, OLLAMA_URL, TIMEOUT_S, extract  # noqa: E402
from .sheet import COLUMNS, build_rows, clean, summary_markdown, to_amount, write_csv, write_xlsx  # noqa: E402


def ollama_status() -> str:
    try:
        tags = httpx.get(f"{OLLAMA_URL}/api/tags", timeout=3).json()
    except httpx.HTTPError:
        return f"⚠️ Ollama is not running at {OLLAMA_URL}. Start it, then reload this page."
    names = {m.get("name") for m in tags.get("models", [])}
    if MODEL not in names:
        return f"⚠️ Model `{MODEL}` is not pulled yet. Run `ollama pull {MODEL}`."
    return f"Model `{MODEL}` is ready on this machine."


def export(rows: list[dict], employee: str, employee_id: str) -> tuple[str, str]:
    out = Path(tempfile.mkdtemp(prefix="receipt2claim-"))
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    xlsx = write_xlsx(rows, out / f"claim-{stamp}.xlsx", employee, employee_id, MODEL)
    csv = write_csv(rows, out / f"claim-{stamp}.csv")
    return str(xlsx), str(csv)


def caption(row: dict) -> str:
    amount = to_amount(row.get("Amount"))
    text = f"#{row['No.']} {clean(row.get('Vendor')) or row['File']}"
    if amount is not None:
        text += f" · Rs {amount:,.0f}"
    if clean(row.get("Needs review")):
        text += " ⚠️"
    return text


def read_receipts(files, employee, employee_id, progress=gr.Progress()):
    if not files:
        raise gr.Error("Add at least one receipt photo.")
    paths = [f if isinstance(f, str) else f.name for f in files]
    results = []
    start = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT_S) as client:
        for i, p in enumerate(paths):
            progress((i, len(paths)), desc=f"Reading receipt {i + 1} of {len(paths)}")
            results.append(extract(p, client=client))
    seconds = time.perf_counter() - start
    rows = build_rows(paths, results)
    xlsx, csv = export(rows, employee, employee_id)
    gallery = [(p, caption(r)) for p, r in zip(paths, rows)]
    return (
        summary_markdown(rows, seconds, MODEL),
        gallery,
        pd.DataFrame(rows, columns=COLUMNS),
        xlsx,
        csv,
    )


def rebuild(table, employee, employee_id):
    if table is None or len(table) == 0:
        raise gr.Error("Read some receipts first.")
    rows = pd.DataFrame(table, columns=COLUMNS).to_dict("records")
    xlsx, csv = export(rows, employee, employee_id)
    return summary_markdown(rows), xlsx, csv


with gr.Blocks(title="Receipt to Claim") as demo:
    gr.Markdown(
        "# Receipt → Claim sheet\n"
        "Drop photos of medical or expense receipts. A Qwen vision model running **on this laptop** reads each one "
        "and fills a claim sheet. Receipts never leave the machine."
    )
    status = gr.Markdown()
    with gr.Row():
        employee = gr.Textbox(label="Employee name")
        employee_id = gr.Textbox(label="Employee ID")
    files = gr.File(label="Receipt photos", file_count="multiple", file_types=["image"])
    read_btn = gr.Button("Read receipts", variant="primary")
    summary = gr.Markdown()
    gallery = gr.Gallery(label="Receipts", columns=4, height="auto", object_fit="contain")
    table = gr.Dataframe(
        headers=COLUMNS,
        interactive=True,
        wrap=True,
        label="Claim rows. Fix any cell that is wrong, then rebuild the sheet.",
    )
    rebuild_btn = gr.Button("Rebuild sheet from my edits")
    with gr.Row():
        xlsx_file = gr.File(label="Excel claim sheet")
        csv_file = gr.File(label="CSV")

    demo.load(ollama_status, outputs=status)
    read_btn.click(
        read_receipts,
        inputs=[files, employee, employee_id],
        outputs=[summary, gallery, table, xlsx_file, csv_file],
    )
    rebuild_btn.click(rebuild, inputs=[table, employee, employee_id], outputs=[summary, xlsx_file, csv_file])


def main(port: int | None = None, open_browser: bool = True) -> None:
    demo.queue().launch(server_name="127.0.0.1", server_port=port, inbrowser=open_browser)


if __name__ == "__main__":
    main()
