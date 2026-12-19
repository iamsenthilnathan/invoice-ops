from decimal import Decimal
from enum import Enum
from typing import Generic, List, Optional, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


class FieldStatus(str, Enum):
    VERIFIED = "VERIFIED"
    MISSING = "MISSING"
    AMBIGUOUS = "AMBIGUOUS"


class ExtractedField(BaseModel, Generic[T]):
    value: Optional[T] = None
    confidence: Decimal = Field(default=Decimal("0.0"), ge=Decimal("0.0"), le=Decimal("1.0"))
    evidence: Optional[str] = None
    page_number: Optional[int] = None
    status: FieldStatus = FieldStatus.MISSING

    def model_post_init(self, __context) -> None:
        if self.value is None or (isinstance(self.value, str) and not self.value.strip()):
            self.status = FieldStatus.MISSING
        elif self.status == FieldStatus.MISSING:
            # Default non-empty fields to VERIFIED when caller didn't explicitly flag AMBIGUOUS
            self.status = FieldStatus.VERIFIED


class InvoiceLineItem(BaseModel):
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    evidence: Optional[str] = None
    page_number: Optional[int] = None


class ExtractedInvoice(BaseModel):
    vendor_name: ExtractedField[str] = Field(default_factory=ExtractedField)
    vendor_tax_id: ExtractedField[str] = Field(default_factory=ExtractedField)
    invoice_number: ExtractedField[str] = Field(default_factory=ExtractedField)
    invoice_date: ExtractedField[str] = Field(default_factory=ExtractedField)
    po_number: ExtractedField[str] = Field(default_factory=ExtractedField)
    currency: ExtractedField[str] = Field(
        default_factory=lambda: ExtractedField(value="USD", confidence=Decimal("1.0"), status=FieldStatus.VERIFIED)
    )
    subtotal: ExtractedField[Decimal] = Field(default_factory=ExtractedField)
    tax_amount: ExtractedField[Decimal] = Field(default_factory=ExtractedField)
    discount_amount: ExtractedField[Decimal] = Field(default_factory=ExtractedField)
    total_amount: ExtractedField[Decimal] = Field(default_factory=ExtractedField)
    line_items: List[InvoiceLineItem] = Field(default_factory=list)
    overall_confidence: Decimal = Field(default=Decimal("0.0"), ge=Decimal("0.0"), le=Decimal("1.0"))
    extraction_method: Optional[str] = None  # PDF_TEXT | OCR | MIXED | LLM | DETERMINISTIC_FALLBACK
    line_items_expected: bool = False
    warnings: List[str] = Field(default_factory=list)
