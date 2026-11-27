"""The fields read from one receipt. The JSON schema of `Receipt` is sent to Ollama as the
output format, so the model can only answer with these keys and types."""

from typing import Literal

from pydantic import BaseModel

Category = Literal[
    "consultation",
    "medicine",
    "lab_test",
    "hospital",
    "dental",
    "optical",
    "fuel",
    "meals",
    "travel",
    "lodging",
    "office_supplies",
    "other",
]

CATEGORY_LABELS: dict[str, str] = {
    "consultation": "Doctor consultation",
    "medicine": "Medicine / pharmacy",
    "lab_test": "Lab test / diagnostics",
    "hospital": "Hospital / procedure",
    "dental": "Dental",
    "optical": "Optical",
    "fuel": "Fuel",
    "meals": "Meals",
    "travel": "Travel",
    "lodging": "Lodging",
    "office_supplies": "Office supplies",
    "other": "Other",
}


class LineItem(BaseModel):
    description: str
    amount: float | None


class Receipt(BaseModel):
    # Field order is generation order: the model reads the header, then the items,
    # then the totals, and picks a category last, once it has seen everything.
    is_receipt: bool
    vendor_name: str | None
    vendor_city: str | None
    date: str | None
    receipt_number: str | None
    fbr_invoice_number: str | None
    customer_name: str | None
    items: list[LineItem]
    subtotal: float | None
    discount: float | None
    tax: float | None
    # Copy of the final-amount line exactly as written ("Total 790", "T - 700/-", "Rs 2500/-").
    # Writing it out before the number makes a small model look before it converts, and it
    # gives the reviewer the evidence next to the value.
    total_as_written: str | None
    total: float | None
    currency: str | None
    category: Category
