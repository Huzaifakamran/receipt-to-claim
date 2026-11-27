"""Read one receipt image with a local Qwen vision model served by Ollama."""

from __future__ import annotations

import base64
import io
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from PIL import Image, ImageOps
from pydantic import ValidationError

from .amounts import parse_written_amount
from .schema import Receipt

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434").rstrip("/")
MODEL = os.environ.get("RECEIPT_MODEL", "qwen3.5:4b")
# Longest image side sent to the model. Receipts are tall and narrow; 1600 px keeps
# small print legible without blowing up the number of image tokens.
MAX_SIDE = int(os.environ.get("RECEIPT_MAX_SIDE", "1600"))
NUM_CTX = int(os.environ.get("RECEIPT_NUM_CTX", "8192"))
TIMEOUT_S = float(os.environ.get("RECEIPT_TIMEOUT_S", "300"))
# Qwen3.5 can reason before answering. Slower, but better on handwritten amounts.
THINK = os.environ.get("RECEIPT_THINK", "0").lower() in {"1", "true", "yes"}

PROMPT = """Read this receipt photo and fill in the JSON fields.
Receipts are mostly from Pakistan (pharmacies, clinics, labs, hospitals, fuel stations, restaurants, ride-hailing) and may mix English and Urdu.

Rules:
- Copy names and numbers exactly as printed. If a field is not printed or not readable, use null. Never guess.
- Amounts are plain numbers: "Rs. 1,250/-" becomes 1250. A comma or dot followed by exactly three digits is a thousands separator: "45.500" becomes 45500.
- Amounts are often handwritten. When an amount is crossed out or overwritten, use the final one. If the paper has a printed or written Total, that is the total, even when the item lines add up to more (a discount was given).
- Only fill total when an amount paid is written on the paper. A prescription or appointment slip with no amount has total null.
- total_as_written: copy the final amount exactly as it appears on the paper, with its label, e.g. "Total 790", "T - 700/-", "Net Payable Rs 997.50", "Rs 2500/-". Clinics often write the fee in a margin or corner. Then set total to that number. Do not add separate lines together yourself.
- total is the final amount the customer paid (Grand Total, Net Amount, Net Payable, Total). Not cash tendered, not change returned.
- date is the purchase date as YYYY-MM-DD. Pakistani receipts print the day first (28/11/2026 or 28-11-26).
- items: each purchased line with its line amount. Use an empty list when there are no item lines.
- fbr_invoice_number: the FBR POS invoice number, only if printed.
- customer_name: the patient or customer name, only if printed.
- currency: ISO code, PKR unless another currency is printed.
- category: consultation (doctor or clinic fee), medicine (pharmacy), lab_test, hospital (admission, procedure, emergency), dental, optical, fuel, meals, travel (taxi, ride-hailing, air, bus, train), lodging, office_supplies, other.
- is_receipt: false if the image is not a receipt, invoice or bill."""


@dataclass
class Extraction:
    receipt: Receipt | None
    seconds: float
    error: str | None = None
    raw: str = ""
    stats: dict = field(default_factory=dict)


def encode_image(source: str | Path | Image.Image) -> str:
    """Upright, RGB, longest side <= MAX_SIDE, as base64 JPEG."""
    img = source if isinstance(source, Image.Image) else Image.open(source)
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def build_request(image_b64: str, model: str = MODEL, think: bool = THINK) -> dict:
    return {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT, "images": [image_b64]}],
        "format": Receipt.model_json_schema(),
        "stream": False,
        "think": think,
        "keep_alive": "30m",
        "options": {"temperature": 0, "num_ctx": NUM_CTX},
    }


def extract(
    source: str | Path | Image.Image,
    model: str = MODEL,
    client: httpx.Client | None = None,
) -> Extraction:
    start = time.perf_counter()
    raw = ""
    try:
        payload = build_request(encode_image(source), model)
        if client is None:
            with httpx.Client(timeout=TIMEOUT_S) as c:
                response = c.post(f"{OLLAMA_URL}/api/chat", json=payload)
        else:
            response = client.post(f"{OLLAMA_URL}/api/chat", json=payload)
        response.raise_for_status()
        body = response.json()
        raw = body["message"]["content"]
        stats = {
            k: body.get(k)
            for k in ("prompt_eval_count", "eval_count", "eval_duration", "load_duration", "total_duration")
        }
        receipt = Receipt.model_validate_json(raw)
        # The model copies the total line well but sometimes converts it badly
        # ("TOTAL 31.000" -> 31.0). Convert the copied text in code and trust that.
        written = parse_written_amount(receipt.total_as_written)
        if written is not None and (receipt.total is None or abs(written - receipt.total) > 0.005):
            stats["model_total"] = receipt.total
            receipt.total = written
        return Extraction(receipt, time.perf_counter() - start, raw=raw, stats=stats)
    except httpx.ConnectError:
        msg = f"Ollama is not reachable at {OLLAMA_URL}. Start Ollama and run: ollama pull {model}"
        return Extraction(None, time.perf_counter() - start, error=msg)
    except httpx.HTTPStatusError as exc:
        msg = f"Ollama returned {exc.response.status_code}: {exc.response.text[:300]}"
        return Extraction(None, time.perf_counter() - start, error=msg)
    except (httpx.HTTPError, ValidationError, ValueError, KeyError, OSError) as exc:
        return Extraction(None, time.perf_counter() - start, error=f"{type(exc).__name__}: {exc}", raw=raw)
