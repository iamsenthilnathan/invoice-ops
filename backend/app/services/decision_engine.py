from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import List, Optional

from app.config import ToleranceConfig
from app.db.seed import normalize_name
from app.schemas.decision import (
    DecisionResult,
    DecisionStatus,
    RuleOutcome,
    ValidationCheck,
)
from app.schemas.invoice import ExtractedInvoice, FieldStatus


def to_cents(amount: Decimal) -> int:
    return int((amount * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def cents_to_str(cents: int) -> str:
    return f"${Decimal(cents) / Decimal('100'):.2f}"


@dataclass(frozen=True)
class POLineItemContext:
    description: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


@dataclass(frozen=True)
class POContext:
    po_number: str
    vendor_name: str
    vendor_normalized_name: str
    vendor_status: str
    po_status: str
    total_amount_cents: int
    invoiced_amount_cents: int
    currency: str = "USD"
    line_items: List[POLineItemContext] = field(default_factory=list)

    @property
    def remaining_balance_cents(self) -> int:
        return max(0, self.total_amount_cents - self.invoiced_amount_cents)


@dataclass(frozen=True)
class DuplicateContext:
    duplicate_file_run_id: Optional[int] = None
    matching_invoice_run_id: Optional[int] = None
    matching_content_fingerprint: Optional[str] = None
    current_content_fingerprint: Optional[str] = None


def _match_po_line_item(inv_desc: str, po_items: List[POLineItemContext]) -> Optional[POLineItemContext]:
    norm_inv = normalize_name(inv_desc)
    for item in po_items:
        norm_po = normalize_name(item.description)
        if norm_inv == norm_po or norm_inv in norm_po or norm_po in norm_inv:
            return item
    # Fallback: token overlap >= 0.6
    inv_tokens = set(norm_inv.split())
    best_item = None
    best_score = 0.0
    for item in po_items:
        po_tokens = set(normalize_name(item.description).split())
        if not po_tokens or not inv_tokens:
            continue
        score = len(inv_tokens & po_tokens) / max(len(inv_tokens), len(po_tokens))
        if score >= 0.6 and score > best_score:
            best_score = score
            best_item = item
    return best_item


def evaluate_invoice_decision(
    invoice: ExtractedInvoice,
    po: Optional[POContext],
    duplicates: DuplicateContext,
    tolerance: ToleranceConfig = ToleranceConfig(),
) -> DecisionResult:
    """
    Pure deterministic decision engine.
    Evaluates extracted invoice data against PO context, duplicate context,
    and explicit tolerance rules. Never mutates state.
    """
    checks: List[ValidationCheck] = []
    reasons: List[str] = []

    # 1. Confirmed duplicate file (SHA-256 hash match) -> REJECTED
    if duplicates.duplicate_file_run_id is not None:
        msg = f"Exact file already processed in run #{duplicates.duplicate_file_run_id}."
        checks.append(
            ValidationCheck(
                rule_evaluated="DUPLICATE_FILE_CHECK",
                observed_value=f"Matches run #{duplicates.duplicate_file_run_id}",
                expected_value="Unique file hash",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="DUPLICATE_FILE_CHECK",
            observed_value="Unique",
            expected_value="Unique file hash",
            outcome=RuleOutcome.PASS,
            reason="File hash has not been processed before.",
        )
    )

    # 2. Missing, ambiguous, or uncertain critical fields -> NEEDS_REVIEW
    critical_fields = {
        "vendor_name": invoice.vendor_name,
        "invoice_number": invoice.invoice_number,
        "po_number": invoice.po_number,
        "total_amount": invoice.total_amount,
    }
    missing_or_uncertain: List[str] = []
    for name, fld in critical_fields.items():
        if fld.value is None or (isinstance(fld.value, str) and not fld.value.strip()):
            missing_or_uncertain.append(f"{name} (missing)")
        elif fld.status == FieldStatus.AMBIGUOUS:
            missing_or_uncertain.append(f"{name} (ambiguous/unverified)")
        elif fld.confidence < tolerance.min_extraction_confidence:
            missing_or_uncertain.append(
                f"{name} (confidence {fld.confidence} < {tolerance.min_extraction_confidence})"
            )

    if missing_or_uncertain:
        msg = "Critical fields missing, ambiguous, or below confidence threshold: " + ", ".join(missing_or_uncertain)
        checks.append(
            ValidationCheck(
                rule_evaluated="CRITICAL_FIELDS_EXTRACTION",
                observed_value=", ".join(missing_or_uncertain),
                expected_value=f"All critical fields verified with confidence >= {tolerance.min_extraction_confidence}",
                outcome=RuleOutcome.WARN,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="CRITICAL_FIELDS_EXTRACTION",
            observed_value="All present, verified & confident",
            expected_value=f"Confidence >= {tolerance.min_extraction_confidence}",
            outcome=RuleOutcome.PASS,
            reason="All critical fields extracted with verified evidence and sufficient confidence.",
        )
    )

    # 3. Same vendor/invoice number check
    if duplicates.matching_invoice_run_id is not None:
        if (
            duplicates.matching_content_fingerprint
            and duplicates.current_content_fingerprint
            and duplicates.matching_content_fingerprint == duplicates.current_content_fingerprint
        ):
            msg = f"Duplicate vendor/invoice number matching run #{duplicates.matching_invoice_run_id} with identical contents."
            checks.append(
                ValidationCheck(
                    rule_evaluated="DUPLICATE_INVOICE_NUMBER_CHECK",
                    observed_value=f"Matches run #{duplicates.matching_invoice_run_id} (identical)",
                    expected_value="Unique (vendor, invoice_number)",
                    outcome=RuleOutcome.FAIL,
                    reason=msg,
                )
            )
            reasons.append(msg)
            return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)
        else:
            msg = f"Same vendor/invoice number as run #{duplicates.matching_invoice_run_id} but with conflicting contents."
            checks.append(
                ValidationCheck(
                    rule_evaluated="DUPLICATE_INVOICE_NUMBER_CHECK",
                    observed_value=f"Matches run #{duplicates.matching_invoice_run_id} (conflicting)",
                    expected_value="Unique (vendor, invoice_number)",
                    outcome=RuleOutcome.WARN,
                    reason=msg,
                )
            )
            reasons.append(msg)
            return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="DUPLICATE_INVOICE_NUMBER_CHECK",
            observed_value=str(invoice.invoice_number.value),
            expected_value="Unique (vendor, invoice_number)",
            outcome=RuleOutcome.PASS,
            reason="No prior active run with this vendor and invoice number.",
        )
    )

    # 4. PO existence & status -> REJECTED if invalid/closed
    if po is None:
        msg = f"Purchase Order '{invoice.po_number.value}' not found."
        checks.append(
            ValidationCheck(
                rule_evaluated="PO_EXISTENCE_AND_STATUS",
                observed_value=str(invoice.po_number.value),
                expected_value="Existing OPEN or PARTIALLY_INVOICED PO",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    if po.po_status not in ("OPEN", "PARTIALLY_INVOICED"):
        msg = f"Purchase Order '{po.po_number}' is {po.po_status} and cannot accept invoices."
        checks.append(
            ValidationCheck(
                rule_evaluated="PO_EXISTENCE_AND_STATUS",
                observed_value=po.po_status,
                expected_value="OPEN or PARTIALLY_INVOICED",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="PO_EXISTENCE_AND_STATUS",
            observed_value=po.po_status,
            expected_value="OPEN or PARTIALLY_INVOICED",
            outcome=RuleOutcome.PASS,
            reason=f"PO '{po.po_number}' is active ({po.po_status}).",
        )
    )

    # 5. Vendor match & active status -> REJECTED if mismatch or inactive
    #    Exception: if extraction came from OCR/MIXED and only whitespace/punctuation differs,
    #    route to NEEDS_REVIEW so noisy scans are never silently accepted OR falsely rejected.
    inv_vendor_norm = normalize_name(str(invoice.vendor_name.value))
    if inv_vendor_norm != po.vendor_normalized_name:
        compact_inv = "".join(ch for ch in inv_vendor_norm if ch.isalnum())
        compact_po = "".join(ch for ch in po.vendor_normalized_name if ch.isalnum())
        is_ocr_source = bool(invoice.extraction_method and ("OCR" in invoice.extraction_method or "MIXED" in invoice.extraction_method))
        if is_ocr_source and compact_inv and compact_inv == compact_po:
            msg = (
                f"OCR vendor name '{invoice.vendor_name.value}' closely matches PO vendor "
                f"'{po.vendor_name}' (spacing/punctuation difference). Manual verification required."
            )
            checks.append(
                ValidationCheck(
                    rule_evaluated="VENDOR_MATCH",
                    observed_value=str(invoice.vendor_name.value),
                    expected_value=po.vendor_name,
                    outcome=RuleOutcome.WARN,
                    reason=msg,
                )
            )
            reasons.append(msg)
            return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

        msg = f"Invoice vendor '{invoice.vendor_name.value}' does not match PO vendor '{po.vendor_name}'."
        checks.append(
            ValidationCheck(
                rule_evaluated="VENDOR_MATCH",
                observed_value=str(invoice.vendor_name.value),
                expected_value=po.vendor_name,
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    if po.vendor_status != "ACTIVE":
        msg = f"Vendor '{po.vendor_name}' is {po.vendor_status}."
        checks.append(
            ValidationCheck(
                rule_evaluated="VENDOR_ACTIVE_STATUS",
                observed_value=po.vendor_status,
                expected_value="ACTIVE",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="VENDOR_MATCH",
            observed_value=str(invoice.vendor_name.value),
            expected_value=po.vendor_name,
            outcome=RuleOutcome.PASS,
            reason="Vendor matches PO and is ACTIVE.",
        )
    )

    # 6. Currency match -> REJECTED on mismatch
    inv_currency = (invoice.currency.value or "").strip().upper()
    po_currency = (po.currency or "USD").strip().upper()
    if inv_currency and inv_currency != po_currency:
        msg = f"Invoice currency '{inv_currency}' does not match PO currency '{po_currency}'."
        checks.append(
            ValidationCheck(
                rule_evaluated="CURRENCY_MATCH",
                observed_value=inv_currency,
                expected_value=po_currency,
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="CURRENCY_MATCH",
            observed_value=inv_currency or po_currency,
            expected_value=po_currency,
            outcome=RuleOutcome.PASS,
            reason=f"Currency '{po_currency}' matches PO.",
        )
    )

    # 7. Financial & PO balance check (never exceed PO remaining balance)
    assert invoice.total_amount.value is not None
    invoice_total_cents = to_cents(invoice.total_amount.value)
    if invoice_total_cents <= 0:
        msg = f"Invoice total {cents_to_str(invoice_total_cents)} must be positive."
        checks.append(
            ValidationCheck(
                rule_evaluated="POSITIVE_TOTAL_AMOUNT",
                observed_value=cents_to_str(invoice_total_cents),
                expected_value="> $0.00",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    remaining_cents = po.remaining_balance_cents
    if invoice_total_cents > remaining_cents:
        msg = (
            f"Invoice total {cents_to_str(invoice_total_cents)} exceeds PO '{po.po_number}' "
            f"remaining balance of {cents_to_str(remaining_cents)}."
        )
        checks.append(
            ValidationCheck(
                rule_evaluated="PO_REMAINING_BALANCE",
                observed_value=cents_to_str(invoice_total_cents),
                expected_value=f"<= {cents_to_str(remaining_cents)}",
                outcome=RuleOutcome.FAIL,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.REJECTED, checks=checks, reasons=reasons)

    checks.append(
        ValidationCheck(
            rule_evaluated="PO_REMAINING_BALANCE",
            observed_value=cents_to_str(invoice_total_cents),
            expected_value=f"<= {cents_to_str(remaining_cents)}",
            outcome=RuleOutcome.PASS,
            reason=f"Invoice total fits within PO remaining balance ({cents_to_str(remaining_cents)}).",
        )
    )

    # 8. Arithmetic consistency check (subtotal + tax - discount == total within abs tolerance)
    if invoice.subtotal.value is not None and invoice.tax_amount.value is not None:
        discount_val = invoice.discount_amount.value if invoice.discount_amount.value is not None else Decimal("0.00")
        expected_total_cents = to_cents(invoice.subtotal.value + invoice.tax_amount.value - discount_val)
        diff_cents = abs(invoice_total_cents - expected_total_cents)
        abs_tol_cents = to_cents(tolerance.amount_variance_abs)
        if diff_cents > abs_tol_cents:
            msg = (
                f"Invoice total {cents_to_str(invoice_total_cents)} differs from "
                f"subtotal + tax - discount ({cents_to_str(expected_total_cents)}) by {cents_to_str(diff_cents)}."
            )
            checks.append(
                ValidationCheck(
                    rule_evaluated="ARITHMETIC_CONSISTENCY",
                    observed_value=cents_to_str(invoice_total_cents),
                    expected_value=f"{cents_to_str(expected_total_cents)} (±{cents_to_str(abs_tol_cents)})",
                    outcome=RuleOutcome.WARN,
                    reason=msg,
                )
            )
            reasons.append(msg)
            return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

        checks.append(
            ValidationCheck(
                rule_evaluated="ARITHMETIC_CONSISTENCY",
                observed_value=cents_to_str(invoice_total_cents),
                expected_value=f"{cents_to_str(expected_total_cents)} (±{cents_to_str(abs_tol_cents)})",
                outcome=RuleOutcome.PASS,
                reason="Subtotal + tax - discount matches invoice total within tolerance.",
            )
        )

    # 9. Line-item quantity & unit-price validation
    if po.line_items and not invoice.line_items:
        msg = (
            "Invoice does not contain extracted line items required to validate "
            f"against {len(po.line_items)} purchase order line item(s)."
        )
        checks.append(
            ValidationCheck(
                rule_evaluated="LINE_ITEM_EXTRACTION_INCOMPLETE",
                observed_value="0 line items extracted",
                expected_value=f"At least 1 line item matched against {len(po.line_items)} PO line(s)",
                outcome=RuleOutcome.WARN,
                reason=msg,
            )
        )
        reasons.append(msg)
        return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

    if po.line_items and invoice.line_items:
        abs_tol_cents = to_cents(tolerance.amount_variance_abs)
        line_issues: List[str] = []
        for inv_item in invoice.line_items:
            calc_line_cents = to_cents(inv_item.quantity * inv_item.unit_price)
            obs_line_cents = to_cents(inv_item.line_total)
            if abs(calc_line_cents - obs_line_cents) > abs_tol_cents:
                line_issues.append(
                    f"'{inv_item.description}': qty×price ({cents_to_str(calc_line_cents)}) != line total ({cents_to_str(obs_line_cents)})"
                )
                continue

            matched = _match_po_line_item(inv_item.description, po.line_items)
            if matched is None:
                line_issues.append(f"'{inv_item.description}': no matching PO line item")
                continue

            if inv_item.quantity > Decimal(matched.quantity):
                line_issues.append(
                    f"'{inv_item.description}': quantity {inv_item.quantity} exceeds PO quantity {matched.quantity}"
                )

            inv_unit_cents = to_cents(inv_item.unit_price)
            price_diff = abs(inv_unit_cents - matched.unit_price_cents)
            max_price_diff = max(abs_tol_cents, int(Decimal(matched.unit_price_cents) * tolerance.amount_variance_pct))
            if price_diff > max_price_diff:
                line_issues.append(
                    f"'{inv_item.description}': unit price {cents_to_str(inv_unit_cents)} differs from PO price {cents_to_str(matched.unit_price_cents)}"
                )

        if line_issues:
            msg = "Line-item validation issues: " + "; ".join(line_issues)
            checks.append(
                ValidationCheck(
                    rule_evaluated="LINE_ITEM_MATCHING",
                    observed_value=f"{len(line_issues)} issue(s)",
                    expected_value="All line items match PO quantity & unit price within tolerance",
                    outcome=RuleOutcome.WARN,
                    reason=msg,
                )
            )
            reasons.append(msg)
            return DecisionResult(status=DecisionStatus.NEEDS_REVIEW, checks=checks, reasons=reasons)

        checks.append(
            ValidationCheck(
                rule_evaluated="LINE_ITEM_MATCHING",
                observed_value=f"{len(invoice.line_items)} matched",
                expected_value="All line items match PO quantity & unit price within tolerance",
                outcome=RuleOutcome.PASS,
                reason="All invoice line items match PO quantities and unit prices within tolerance.",
            )
        )

    reasons.append("All validation rules passed.")
    return DecisionResult(status=DecisionStatus.APPROVED, checks=checks, reasons=reasons)
