from decimal import Decimal
import pytest

from app.config import ToleranceConfig
from app.db.seed import normalize_name
from app.schemas.decision import DecisionStatus
from app.schemas.invoice import ExtractedField, ExtractedInvoice
from app.services.decision_engine import (
    DuplicateContext,
    POContext,
    evaluate_invoice_decision,
)


def make_valid_invoice(
    vendor: str = "Acme Cloud Services Inc.",
    invoice_number: str = "INV-2026-001",
    po_number: str = "PO-2026-1001",
    total: Decimal = Decimal("4000.00"),
    subtotal: Decimal = Decimal("4000.00"),
    tax: Decimal = Decimal("0.00"),
    confidence: Decimal = Decimal("0.95"),
) -> ExtractedInvoice:
    return ExtractedInvoice(
        vendor_name=ExtractedField(value=vendor, confidence=confidence, evidence="Vendor header"),
        invoice_number=ExtractedField(value=invoice_number, confidence=confidence, evidence="Invoice #"),
        invoice_date=ExtractedField(value="2026-12-01", confidence=confidence, evidence="Date"),
        po_number=ExtractedField(value=po_number, confidence=confidence, evidence="PO Ref"),
        subtotal=ExtractedField(value=subtotal, confidence=confidence, evidence="Subtotal"),
        tax_amount=ExtractedField(value=tax, confidence=confidence, evidence="Tax"),
        total_amount=ExtractedField(value=total, confidence=confidence, evidence="Total"),
        overall_confidence=confidence,
    )


def make_po_context(
    po_number: str = "PO-2026-1001",
    vendor_name: str = "Acme Cloud Services Inc.",
    vendor_status: str = "ACTIVE",
    po_status: str = "OPEN",
    total_cents: int = 1000000,
    invoiced_cents: int = 0,
) -> POContext:
    return POContext(
        po_number=po_number,
        vendor_name=vendor_name,
        vendor_normalized_name=normalize_name(vendor_name),
        vendor_status=vendor_status,
        po_status=po_status,
        total_amount_cents=total_cents,
        invoiced_amount_cents=invoiced_cents,
    )


def test_clean_invoice_is_approved():
    invoice = make_valid_invoice(total=Decimal("4000.00"), subtotal=Decimal("4000.00"), tax=Decimal("0.00"))
    po = make_po_context(total_cents=1000000, invoiced_cents=0)
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.APPROVED
    assert any(c.rule_evaluated == "PO_REMAINING_BALANCE" and c.outcome == "PASS" for c in result.checks)


def test_duplicate_file_hash_is_rejected():
    invoice = make_valid_invoice()
    po = make_po_context()
    dups = DuplicateContext(duplicate_file_run_id=42)
    result = evaluate_invoice_decision(invoice, po, dups, ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert result.checks[0].rule_evaluated == "DUPLICATE_FILE_CHECK"
    assert result.checks[0].outcome == "FAIL"


def test_same_vendor_invoice_number_conflicting_contents_needs_review():
    invoice = make_valid_invoice()
    po = make_po_context()
    dups = DuplicateContext(
        matching_invoice_run_id=7,
        matching_content_fingerprint="abc123",
        current_content_fingerprint="xyz999",
    )
    result = evaluate_invoice_decision(invoice, po, dups, ToleranceConfig())

    assert result.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "DUPLICATE_INVOICE_NUMBER_CHECK" and c.outcome == "WARN" for c in result.checks)


def test_same_vendor_invoice_number_identical_contents_is_rejected():
    invoice = make_valid_invoice()
    po = make_po_context()
    dups = DuplicateContext(
        matching_invoice_run_id=7,
        matching_content_fingerprint="abc123",
        current_content_fingerprint="abc123",
    )
    result = evaluate_invoice_decision(invoice, po, dups, ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "DUPLICATE_INVOICE_NUMBER_CHECK" and c.outcome == "FAIL" for c in result.checks)


def test_missing_critical_field_needs_review():
    invoice = make_valid_invoice()
    invoice.po_number = ExtractedField(value=None, confidence=Decimal("0.0"))
    po = make_po_context()
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "CRITICAL_FIELDS_EXTRACTION" and c.outcome == "WARN" for c in result.checks)


def test_low_confidence_critical_field_needs_review():
    invoice = make_valid_invoice()
    invoice.total_amount = ExtractedField(value=Decimal("4000.00"), confidence=Decimal("0.55"))
    po = make_po_context()
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "CRITICAL_FIELDS_EXTRACTION" and c.outcome == "WARN" for c in result.checks)


def test_cumulative_po_exhaustion_is_rejected():
    # PO has $10,000 total, $6,000 already invoiced -> $4,000 remaining
    po = make_po_context(total_cents=1000000, invoiced_cents=600000, po_status="PARTIALLY_INVOICED")
    invoice = make_valid_invoice(total=Decimal("4500.00"), subtotal=Decimal("4500.00"), tax=Decimal("0.00"))
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "PO_REMAINING_BALANCE" and c.outcome == "FAIL" for c in result.checks)


def test_closed_po_is_rejected():
    po = make_po_context(po_status="CLOSED")
    invoice = make_valid_invoice()
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "PO_EXISTENCE_AND_STATUS" and c.outcome == "FAIL" for c in result.checks)


def test_vendor_mismatch_is_rejected():
    po = make_po_context(vendor_name="Acme Cloud Services Inc.")
    invoice = make_valid_invoice(vendor="Some Other Vendor LLC")
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "VENDOR_MATCH" and c.outcome == "FAIL" for c in result.checks)


def test_invoice_exact_remaining_po_balance_is_approved():
    # PO has $10,000.00 total, $6,000.00 already invoiced -> $4,000.00 remaining
    po = make_po_context(total_cents=1000000, invoiced_cents=600000, po_status="PARTIALLY_INVOICED")
    invoice = make_valid_invoice(total=Decimal("4000.00"), subtotal=Decimal("4000.00"), tax=Decimal("0.00"))
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.APPROVED
    assert any(c.rule_evaluated == "PO_REMAINING_BALANCE" and c.outcome == "PASS" for c in result.checks)


def test_invoice_exceeding_po_balance_by_one_cent_is_rejected():
    po = make_po_context(total_cents=1000000, invoiced_cents=600000, po_status="PARTIALLY_INVOICED")
    invoice = make_valid_invoice(total=Decimal("4000.01"), subtotal=Decimal("4000.01"), tax=Decimal("0.00"))
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "PO_REMAINING_BALANCE" and c.outcome == "FAIL" for c in result.checks)


def test_zero_invoice_amount_is_rejected():
    po = make_po_context()
    invoice = make_valid_invoice(total=Decimal("0.00"), subtotal=Decimal("0.00"), tax=Decimal("0.00"))
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "POSITIVE_TOTAL_AMOUNT" and c.outcome == "FAIL" for c in result.checks)


def test_negative_invoice_amount_is_rejected():
    po = make_po_context()
    invoice = make_valid_invoice(total=Decimal("-100.00"), subtotal=Decimal("-100.00"), tax=Decimal("0.00"))
    result = evaluate_invoice_decision(invoice, po, DuplicateContext(), ToleranceConfig())

    assert result.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "POSITIVE_TOTAL_AMOUNT" and c.outcome == "FAIL" for c in result.checks)

