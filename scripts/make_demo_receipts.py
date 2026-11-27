"""Draw a pack of fictional Pakistani receipts for demos and screenshots.

Every shop, person and number here is made up, so the demo can be shown in public
without anyone's medical details. Includes one duplicate and one old receipt so the
review flags show up.

    uv run python scripts/make_demo_receipts.py data/demo
"""

import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

MONO = "C:/Windows/Fonts/consola.ttf"
SANS_BOLD = "C:/Windows/Fonts/arialbd.ttf"
HAND = "C:/Windows/Fonts/segoepr.ttf"  # Segoe Print, a handwriting-like font on Windows


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


RECEIPTS = {
    "01-pharmacy.png": [
        (SANS_BOLD, 34, "AL-NOOR PHARMACY"),
        (MONO, 20, "Plot 22-C, Khayaban-e-Ittehad"),
        (MONO, 20, "DHA Phase 6, Karachi"),
        (MONO, 20, "NTN: 0000000-0"),
        (MONO, 22, ""),
        (MONO, 22, "Invoice: ANP-104233"),
        (MONO, 22, "Date: 20-11-2026  19:05"),
        (MONO, 22, "Customer: Walk-in"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Item               Qty     Amount"),
        (MONO, 22, "Risek 40mg Cap      14   1,036.00"),
        (MONO, 22, "Panadol Extra       20     240.00"),
        (MONO, 22, "Surbex-Z Tab        30     870.00"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Gross Amount             2,146.00"),
        (MONO, 22, "Discount 10%              -214.60"),
        (SANS_BOLD, 28, "NET PAYABLE  Rs 1,931.40"),
        (MONO, 22, ""),
        (MONO, 20, "FBR Invoice # 7700112233NOV2026A1"),
        (MONO, 20, "Verify on Tax Asaan app"),
    ],
    "02-lab.png": [
        (SANS_BOLD, 32, "CRESCENT DIAGNOSTIC LAB"),
        (MONO, 20, "Jail Road, Lahore  |  042-0000000"),
        (MONO, 22, ""),
        (MONO, 22, "Patient: Ayesha Khan   Age 34 F"),
        (MONO, 22, "Lab No: CDL-26-55810"),
        (MONO, 22, "Booking Date: 18/11/2026"),
        (MONO, 22, "Referred By: Self"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Test                      Charges"),
        (MONO, 22, "CBC                       1,200"),
        (MONO, 22, "Lipid Profile             2,400"),
        (MONO, 22, "HbA1c                     2,150"),
        (MONO, 22, "---------------------------------"),
        (SANS_BOLD, 26, "Total Amount        Rs. 5,750/-"),
        (MONO, 22, "Paid (Card)               5,750"),
        (MONO, 22, "Balance                       0"),
    ],
    "03-clinic-slip.png": [
        (SANS_BOLD, 30, "Dr. Sana Iqbal"),
        (MONO, 20, "MBBS, FCPS (Medicine)"),
        (MONO, 20, "Family Care Clinic, F-10 Markaz, Islamabad"),
        (MONO, 22, ""),
        (MONO, 22, "Receipt No. 0418"),
        (HAND, 30, "Date: 18/11/26"),
        (HAND, 30, "Name: Bilal Ahmed"),
        (MONO, 22, ""),
        (MONO, 22, "Consultation Fee  ________"),
        (HAND, 34, "                 Rs 2000/-"),
        (MONO, 22, "Injection         ________"),
        (MONO, 22, "Dressing          ________"),
        (MONO, 22, ""),
        (HAND, 34, "Total  Rs 2000/-"),
    ],
    "04-fuel.png": [
        (SANS_BOLD, 30, "GREEN STAR FILLING STATION"),
        (MONO, 20, "GT Road, Rawalpindi"),
        (MONO, 22, ""),
        (MONO, 22, "Txn: 88213   Pump 04  Nozzle 2"),
        (MONO, 22, "22/11/2026 08:41"),
        (MONO, 22, "Product: Super Petrol"),
        (MONO, 22, "Rate (Rs/L):        265.10"),
        (MONO, 22, "Volume (L):          25.50"),
        (SANS_BOLD, 26, "Amount (Rs):     6,760.05"),
        (MONO, 22, "Vehicle: LEB-0000"),
        (MONO, 22, "Payment: Cash"),
        (MONO, 20, "Thank you. Drive safe."),
    ],
    "05-restaurant.png": [
        (SANS_BOLD, 32, "KARACHI BIRYANI HOUSE"),
        (MONO, 20, "Tariq Road, Karachi"),
        (MONO, 22, ""),
        (MONO, 22, "Bill # 5521   Table 7"),
        (MONO, 22, "Date 21-11-2026  14:10"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Chicken Biryani x2         1,300"),
        (MONO, 22, "Raita x2                     160"),
        (MONO, 22, "Soft Drink 500ml x2          260"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Sub Total                  1,720"),
        (MONO, 22, "GST 16%                      275"),
        (SANS_BOLD, 26, "Grand Total     Rs 1,995"),
    ],
    "07-old-pharmacy.png": [
        (SANS_BOLD, 34, "MEDICARE CHEMISTS"),
        (MONO, 20, "Saddar, Peshawar"),
        (MONO, 22, ""),
        (MONO, 22, "Cash Memo No. 3312"),
        (MONO, 22, "Date: 02/06/2026"),
        (MONO, 22, "---------------------------------"),
        (MONO, 22, "Augmentin 625 x1            780"),
        (MONO, 22, "Brufen 400 x10              120"),
        (MONO, 22, "---------------------------------"),
        (SANS_BOLD, 26, "Total   Rs 900"),
    ],
}


def draw(lines, seed: int) -> Image.Image:
    rnd = random.Random(seed)
    w = 620
    h = 70 + sum(size + 16 for _, size, _ in lines)
    paper = Image.new("RGB", (w, h), (250, 249, 244))
    d = ImageDraw.Draw(paper)
    y = 36
    for path, size, text in lines:
        d.text((34, y), text, fill=(25, 25, 40) if path != HAND else (20, 40, 140), font=font(path, size))
        y += size + 16
    # Photo look: a little blur, a slight tilt, a desk behind it.
    paper = paper.filter(ImageFilter.GaussianBlur(0.6)).rotate(rnd.uniform(-3, 3), expand=True,
                                                               fillcolor=(70, 60, 55))
    desk = Image.new("RGB", (paper.width + 80, paper.height + 80), (70, 60, 55))
    desk.paste(paper, (40, 40))
    return desk


def main(out: str) -> None:
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for i, (name, lines) in enumerate(RECEIPTS.items()):
        draw(lines, seed=i).save(out_dir / name)
    # The same pharmacy receipt photographed twice: should be flagged as a duplicate.
    draw(RECEIPTS["01-pharmacy.png"], seed=99).save(out_dir / "06-pharmacy-again.png")
    print(f"Wrote {len(RECEIPTS) + 1} fictional receipts to {out_dir}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data/demo")
