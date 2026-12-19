from decimal import Decimal
from unittest.mock import MagicMock

from app.config import ToleranceConfig
from app.db.seed import normalize_name
from app.schemas.decision import DecisionStatus
from app.schemas.invoice import ExtractedField, ExtractedInvoice, InvoiceLineItem, FieldStatus
from app.services.decision_engine import (
    DuplicateContext,
    POContext,
    POLineItemContext,
    evaluate_invoice_decision,
)
from app.services.extractor import (
    LLMInvoiceExtractor,
    extract_invoice_hybrid,
    verify_evidence_against_text,
)
from app.services.text_extractor import PageText, TextExtractionResult


def _make_po(po_num="PO-2026-1002", vendor="Apex Office Supplies LLC", total_cents=250000, invoiced_cents=100000):
    return POContext(
        po_number=po_num,
        vendor_name=vendor,
        vendor_normalized_name=normalize_name(vendor),
        vendor_status="ACTIVE",
        po_status="PARTIALLY_INVOICED" if invoiced_cents > 0 else "OPEN",
        total_amount_cents=total_cents,
        invoiced_amount_cents=invoiced_cents,
        currency="USD",
        line_items=[
            POLineItemContext(
                description="Standing Desk Converters",
                quantity=2,
                unit_price_cents=25000,
                line_total_cents=50000,
            )
        ],
    )


def test_negative_discount_from_llm_is_normalized():
    """Covers Milestone 4A.1 ind03_tax_discount_valid.pdf."""
    text = (
        "Vendor: Acme Cloud Services Inc.\n"
        "Invoice Number: IND-2026-003\n"
        "PO Reference: PO-2026-1001\n"
        "Currency: USD\n"
        "Subtotal: $800.00\n"
        "Tax: $64.00\n"
        "Discount: -$14.00\n"
        "Total Due: $850.00\n"
    )
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="Vendor: Acme Cloud Services Inc."),
        invoice_number=ExtractedField(value="IND-2026-003", confidence=Decimal("0.95"), evidence="Invoice Number: IND-2026-003"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="PO Reference: PO-2026-1001"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="Currency: USD"),
        subtotal=ExtractedField(value=Decimal("800.00"), confidence=Decimal("0.95"), evidence="Subtotal: $800.00"),
        tax_amount=ExtractedField(value=Decimal("64.00"), confidence=Decimal("0.95"), evidence="Tax: $64.00"),
        discount_amount=ExtractedField(value=Decimal("-14.00"), confidence=Decimal("0.95"), evidence="Discount: -$14.00"),
        total_amount=ExtractedField(value=Decimal("850.00"), confidence=Decimal("0.95"), evidence="Total Due: $850.00"),
        line_items=[
            InvoiceLineItem(
                description="Standing Desk Converters",
                quantity=Decimal("1"),
                unit_price=Decimal("250.00"),
                line_total=Decimal("250.00"),
            )
        ],
    )
    verified = verify_evidence_against_text(inv, text)
    assert verified.discount_amount.value == Decimal("14.00")

    po = _make_po("PO-2026-1001", "Acme Cloud Services Inc.", 1000000, 0)
    res = evaluate_invoice_decision(verified, po, DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.APPROVED


def test_missing_line_items_without_table_header_needs_review():
    """Even when no table header is detected, a PO with line items requires extracted line items to approve."""
    text = (
        "Vendor: Apex Office Supplies LLC\n"
        "Invoice Number: DEMO-SCAN-005\n"
        "PO Reference: PO-2026-1002\n"
        "Currency: USD\n"
        "Subtotal: $250.00\n"
        "Tax: $0.00\n"
        "Total Due: $250.00\n"
    )
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Apex Office Supplies LLC", confidence=Decimal("0.95"), evidence="Vendor: Apex Office Supplies LLC"),
        invoice_number=ExtractedField(value="DEMO-SCAN-005", confidence=Decimal("0.95"), evidence="Invoice Number: DEMO-SCAN-005"),
        po_number=ExtractedField(value="PO-2026-1002", confidence=Decimal("0.95"), evidence="PO Reference: PO-2026-1002"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="Currency: USD"),
        subtotal=ExtractedField(value=Decimal("250.00"), confidence=Decimal("0.95"), evidence="Subtotal: $250.00"),
        tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="Tax: $0.00"),
        total_amount=ExtractedField(value=Decimal("250.00"), confidence=Decimal("0.95"), evidence="Total Due: $250.00"),
        line_items=[],
        line_items_expected=False,
    )
    verified = verify_evidence_against_text(inv, text)
    po = _make_po("PO-2026-1002", "Apex Office Supplies LLC", 250000, 100000)
    res = evaluate_invoice_decision(verified, po, DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "LINE_ITEM_EXTRACTION_INCOMPLETE" for c in res.checks)


def test_llm_missing_line_items_with_table_header_cannot_auto_approve():
    """Covers Milestone 4A.1 ind08_qty_over.pdf & ind09_price_diff.pdf."""
    text = (
        "Supplier: Apex Office Supplies LLC\n"
        "Invoice ID: IND-2026-008\n"
        "Order Ref: PO-2026-1002\n"
        "Currency: USD\n"
        "Description\nQty\nUnit Price\nLine Total\n"
        "Standing Desk Converters\n3\n250.00\n750.00\n"
        "Subtotal: $750.00\nTax: $0.00\nTotal Due: $750.00\n"
    )
    inv_from_llm = ExtractedInvoice(
        vendor_name=ExtractedField(value="Apex Office Supplies LLC", confidence=Decimal("0.95"), evidence="Supplier: Apex Office Supplies LLC"),
        invoice_number=ExtractedField(value="IND-2026-008", confidence=Decimal("0.95"), evidence="Invoice ID: IND-2026-008"),
        po_number=ExtractedField(value="PO-2026-1002", confidence=Decimal("0.95"), evidence="Order Ref: PO-2026-1002"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="Currency: USD"),
        subtotal=ExtractedField(value=Decimal("750.00"), confidence=Decimal("0.95"), evidence="Subtotal: $750.00"),
        tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="Tax: $0.00"),
        total_amount=ExtractedField(value=Decimal("750.00"), confidence=Decimal("0.95"), evidence="Total Due: $750.00"),
        line_items=[],  # LLM omitted line items!
    )
    verified = verify_evidence_against_text(inv_from_llm, text)
    assert verified.line_items_expected is True

    res = evaluate_invoice_decision(verified, _make_po(), DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "LINE_ITEM_EXTRACTION_INCOMPLETE" for c in res.checks)


def test_conflicting_po_references_flagged_even_when_llm_picks_one():
    """Covers Milestone 4A.1 ind18_ambig_po.pdf."""
    text = (
        "Vendor: Acme Cloud Services Inc.\n"
        "Invoice Number: IND-2026-018\n"
        "PO Reference: PO-2026-1001\n"
        "Order Ref: PO-2026-1002\n"
        "Currency: USD\n"
        "Subtotal: $500.00\nTax: $0.00\nTotal Due: $500.00\n"
    )
    inv_from_llm = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="Vendor: Acme Cloud Services Inc."),
        invoice_number=ExtractedField(value="IND-2026-018", confidence=Decimal("0.95"), evidence="Invoice Number: IND-2026-018"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="PO Reference: PO-2026-1001"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="Currency: USD"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.95"), evidence="Total Due: $500.00"),
    )
    verified = verify_evidence_against_text(inv_from_llm, text)
    assert verified.po_number.status == FieldStatus.AMBIGUOUS

    po = _make_po("PO-2026-1001", "Acme Cloud Services Inc.", 1000000, 0)
    res = evaluate_invoice_decision(verified, po, DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW


def test_hybrid_skips_llm_when_deterministic_is_complete():
    text = (
        "Vendor: Acme Cloud Services Inc.\n"
        "Invoice Number: HYB-SKIP-1\n"
        "PO Reference: PO-2026-1001\n"
        "Currency: USD\n"
        "Subtotal: $500.00\nTax: $0.00\nTotal Due: $500.00\n"
    )
    extraction = TextExtractionResult(
        pages=[PageText(page_number=1, text=text, method="PDF_TEXT", char_count=len(text))],
        full_text=text,
        method="PDF_TEXT",
    )
    mock_llm = MagicMock(spec=LLMInvoiceExtractor)
    mock_llm.is_configured = True
    mock_llm.provider = "groq"

    inv = extract_invoice_hybrid(extraction, llm_extractor=mock_llm)
    assert inv.vendor_name.value == "Acme Cloud Services Inc."
    mock_llm.extract.assert_not_called()


def test_hybrid_invokes_llm_for_missing_field_and_preserves_verified_values():
    text = (
        "ACME CLOUD SERVICES INC.\n"
        "Invoice Number: HYB-REC-1\n"
        "PO Reference: PO-2026-1001\n"
        "Currency: USD\n"
        "Total Due: $500.00\n"
    )
    extraction = TextExtractionResult(
        pages=[PageText(page_number=1, text=text, method="PDF_TEXT", char_count=len(text))],
        full_text=text,
        method="PDF_TEXT",
    )
    mock_llm = MagicMock(spec=LLMInvoiceExtractor)
    mock_llm.is_configured = True
    mock_llm.provider = "groq"
    mock_llm.extract.return_value = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.92"), evidence="ACME CLOUD SERVICES INC."),
        # LLM returns a DIFFERENT total — hybrid MUST preserve deterministic verified $500.00!
        total_amount=ExtractedField(value=Decimal("999.00"), confidence=Decimal("0.90"), evidence="Total Due: $500.00"),
    )

    inv = extract_invoice_hybrid(extraction, llm_extractor=mock_llm)
    mock_llm.extract.assert_called_once()
    assert inv.vendor_name.value == "Acme Cloud Services Inc."
    assert inv.total_amount.value == Decimal("500.00")
    assert "HYBRID(groq)" in (inv.extraction_method or "")
    assert any("AI assistance invoked" in w for w in inv.warnings)
    assert any("disagreed on 'total_amount'" in w for w in inv.warnings)


def test_negative_discount_without_semantic_evidence_flagged_ambiguous():
    text = "Vendor: Acme Cloud Services Inc.\nTotal Due: $500.00\nAdjustment: -$14.00\n"
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="Vendor: Acme Cloud Services Inc."),
        discount_amount=ExtractedField(value=Decimal("-14.00"), confidence=Decimal("0.90"), evidence="Adjustment: -$14.00"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.95"), evidence="Total Due: $500.00"),
    )
    verified = verify_evidence_against_text(inv, text)
    assert verified.discount_amount.status == FieldStatus.AMBIGUOUS
    assert verified.discount_amount.value == Decimal("-14.00")
