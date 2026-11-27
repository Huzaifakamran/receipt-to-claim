# Receipt to Claim

Photos of medical and expense receipts in, a checked claim sheet out. A small Qwen vision model (`qwen3.5:4b`) reads every receipt **on your own laptop** through Ollama, so patient names, prescriptions and amounts never leave the machine.

Built solo for the [Qwen Local Hackathon 2026](https://github.com/junaiddshaukat/finetune-anywhere/tree/main/showcase/qwen-local-hackathon-2026) (Qwen Pakistan).

## The problem

In many Pakistani offices a medical reimbursement claim looks like this: the employee photographs a stack of clinic slips and pharmacy cash memos, pastes the photos into a Word file, and someone in HR or finance retypes every amount and date into a sheet. The receipts are mostly handwritten, often overlap in the photo, and sit next to prescriptions that carry no amount at all.

Two things make a cloud API a poor fit:

- **Privacy.** A medical receipt carries the patient's name, father's name, age, address and what they were treated for.
- **Cost and connectivity.** A claim desk does not want a per-page bill or a dependency on the internet to process paper.

## What it does

1. Drop receipt photos (phone camera or WhatsApp-forwarded images) into the web app.
2. For each photo, Qwen3.5-4B reads the vendor, date, receipt and FBR invoice numbers, patient name, line items, discount, tax and the final total, and picks a category (consultation, medicine, lab test, hospital, fuel, meals, travel, ...).
3. Rule checks flag what a person must look at: missing or unreadable totals and dates, future dates, receipts older than the claim window (90 days by default), items that do not add up, a total that differs from the subtotal with no discount printed, non-PKR currency, duplicates in the same batch, and pages that are not receipts at all.
4. You fix any cell in the table, then download an Excel claim sheet (claim rows, flagged rows highlighted, total, and a by-category summary with live formulas) and a CSV.

```
photo ─► upright + resize (≤1600 px) ─► qwen3.5:4b in Ollama, JSON-schema output ─► rule checks ─► editable table ─► claim.xlsx / .csv
```

Three design choices did most of the work:

- **Structured output.** The `Receipt` pydantic schema is sent as Ollama's `format`, so the model can only answer with valid JSON in the expected shape. 0 malformed outputs in 107 evaluation images.
- **"Total as written" before "total".** The model first copies the final amount line exactly as written (`T - 700/-`, `Total 790`), then gives the number. On handwritten receipts this one field moved total accuracy from 3/7 to 5/7, and the reviewer sees the evidence next to the value.
- **The model reads, code converts.** The copied total line is turned into a number by `receipt2claim/amounts.py`, not by the model, which handles `1,250`, `31.000`, `9.500,00` and `Rs 2500/-` the same way every time.

## Results

All numbers below are real runs on the hardware listed further down. Nothing was fine-tuned.

### Real Pakistani medical receipts (development set)

12 photos from the author's own medical claims: 7 receipts (3 handwritten pharmacy cash memos, 4 clinic fee slips) and 5 prescriptions or OPD tokens with no amount on them. The images are private and are not published. Labels were written by hand and confirmed by the author. These photos were also used while writing the prompt, so treat them as a development set, not a held-out test.

| Field | Correct |
| --- | ---: |
| Vendor | 7 / 7 |
| Category | 7 / 7 |
| Date | 6 / 7 |
| Total | 5 / 7 |
| No total invented on prescription pages | 5 / 5 |

The misses:

- A clinic fee written only in the left margin of a homeopathic prescription (`Rs 2500/-`) was not found, so the total came back empty and the row was flagged "total missing".
- A highlighted handwritten `Rs 11000/-` was read as `Rs 1600/-`. Nothing flagged it. This is the failure that matters: a wrong amount that looks plausible. It is why the sheet keeps "Total as written" next to every amount and why a person still signs the claim.
- `23/1/26` was read as 23 November 2026 instead of 23 January.

### CORD-v2 test split (public, held out)

[CORD-v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) is a public set of real printed receipts from Indonesian shops and restaurants (CC-BY-4.0). 95 of its 100 test receipts have a printed total; only the total is scored, because CORD masks store names and dates. The prompt was frozen before this set was run.

| Run | Totals correct |
| --- | ---: |
| Frozen prompt, held out | **84 / 95 (88.4%)** |
| After error analysis: amount conversion moved from the model into code (post-hoc, same set) | 92 / 95 (96.8%) |

0 malformed outputs. 4.4 s per receipt (p95 6.8 s).

How I got there, honestly:

- The first score was 80/95. Four of those "misses" were a bug in my own label converter: totals printed with cents (`63,000.00`, `9.500,00`, `365000.00`) were turned into amounts 100x too big. The model had them right. Fixing the labels gives 84/95.
- Eight of the remaining eleven misses had the same cause. The model copied the total line correctly (`TOTAL 31.000`, `17,999`) and then converted it wrongly (31.0, 179.99). The fix was to stop asking the model to convert: `receipt2claim/amounts.py` parses the copied text in plain code. Because this change was made after seeing these results, it is reported as a separate post-hoc row, not as the held-out score.
- The other misses are real reading errors: one digit misread (377,859 read as 377,059) and two where it picked the wrong line.

### Things that did not help

- **Thinking mode** (`RECEIPT_THINK=1`): 49 s per image instead of 5 s, and on 3 of 12 images the reasoning used the whole context and no answer came back. Total accuracy did not improve (3/7). Off by default.

## Speed and hardware

- Windows 11 laptop, NVIDIA RTX 4070 Laptop GPU (8 GB), 32 GB RAM, Ollama 0.40.18.
- `qwen3.5:4b`, Q4_K_M, 4.2B parameters plus a 0.33B vision projector. 3.4 GB of VRAM, 100% on the GPU, 8K context.
- About 5 seconds per receipt (p95 6.3 s) after a one-time model load of about 5 seconds, at roughly 62 tokens per second.
- It should also run on a CPU-only laptop with 8 GB of RAM, much more slowly. Not measured.

## Run it locally

Requirements: [Ollama](https://ollama.com/download) and [uv](https://docs.astral.sh/uv/).

```bash
ollama pull qwen3.5:4b
git clone https://github.com/Huzaifakamran/receipt-to-claim.git
cd receipt-to-claim
uv sync
uv run receipt2claim ui          # opens the web app at http://127.0.0.1:7860
```

Try it without your own receipts:

```bash
uv run python scripts/make_demo_receipts.py data/demo     # 7 fictional receipts, incl. a duplicate and an old one
uv run receipt2claim sheet data/demo --out claim.xlsx --employee "Demo User"
```

Score it on your own labelled photos (see `data/labels.example.csv`):

```bash
uv run receipt2claim eval path/to/photos --labels path/to/labels.csv
```

Reproduce the CORD number:

```bash
curl -L -o data/cord/test.parquet https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/test-00000-of-00001-9c204eb3f4e11791.parquet
uv run --with pyarrow python scripts/prepare_cord.py data/cord/test.parquet data/cord
uv run receipt2claim eval data/cord/images --labels data/cord/labels.csv
```

Settings (environment variables): `RECEIPT_MODEL` (default `qwen3.5:4b`), `OLLAMA_URL`, `RECEIPT_MAX_SIDE` (1600), `RECEIPT_NUM_CTX` (8192), `RECEIPT_THINK` (0), `CLAIM_MAX_AGE_DAYS` (90).

## Limitations

- Handwritten amounts are the weak point. A plausible wrong number is not always caught by the rules, so the claim still needs a human sign-off. The tool cuts typing, not checking.
- Day-first dates with a single-digit month (`23/1/26`) can be misread.
- One receipt per photo works best. With two overlapping receipts it reads the one on top.
- Urdu-only receipts were not in the test set.
- HEIC photos (iPhone default) need converting to JPEG first.

## Credits

- [Qwen3.5](https://ollama.com/library/qwen3.5) by the Qwen team, Apache-2.0, served by [Ollama](https://ollama.com).
- [CORD](https://github.com/clovaai/cord) receipt dataset by NAVER Clova (Park et al., 2019), CC-BY-4.0, used for evaluation only.
- [Gradio](https://www.gradio.app), [openpyxl](https://openpyxl.readthedocs.io), [pydantic](https://docs.pydantic.dev), [httpx](https://www.python-httpx.org).

MIT licence.
