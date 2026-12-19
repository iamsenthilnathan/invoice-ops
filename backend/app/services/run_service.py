import hashlib
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.config import ToleranceConfig
from app.db.database import immediate_transaction
from app.db.models import (
    ExecutionStageEvent,
    InvoiceRun,
    PurchaseOrder,
    ValidationResult,
    Vendor,
)
from app.db.seed import normalize_name
from app.schemas.decision import DecisionResult, DecisionStatus
from app.schemas.invoice import ExtractedInvoice
from app.services.decision_engine import (
    DuplicateContext,
    POContext,
    POLineItemContext,
    evaluate_invoice_decision,
    to_cents,
)


def compute_content_fingerprint(invoice: ExtractedInvoice) -> str:
    """Stable SHA-256 fingerprint of key extracted invoice contents."""
    vendor = normalize_name(str(invoice.vendor_name.value or ""))
    inv_num = str(invoice.invoice_number.value or "").strip().lower()
    po_num = str(invoice.po_number.value or "").strip().lower()
    total = str(to_cents(invoice.total_amount.value)) if invoice.total_amount.value is not None else ""
    payload = f"{vendor}|{inv_num}|{po_num}|{total}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def find_duplicate_context(
    db: Session,
    file_hash: str,
    vendor_id: Optional[int],
    invoice_number: Optional[str],
    current_run_id: Optional[int],
    current_content_fingerprint: Optional[str],
) -> DuplicateContext:
    """
    Look up prior runs for file-level and logical duplicates.
    FAILED runs are ignored so a failed upload can be retried cleanly.
    """
    # Match already-decided active runs, or an earlier-created PROCESSING run
    # so concurrent identical uploads deterministically let the first win
    # (never both approve, and never both incorrectly reject).
    if current_run_id is not None:
        dup_filter = or_(
            InvoiceRun.status.in_(["APPROVED", "NEEDS_REVIEW"]),
            and_(InvoiceRun.status == "PROCESSING", InvoiceRun.id < current_run_id),
        )
    else:
        dup_filter = InvoiceRun.status.in_(["APPROVED", "NEEDS_REVIEW", "PROCESSING"])

    file_q = db.query(InvoiceRun).filter(
        InvoiceRun.file_hash == file_hash,
        dup_filter,
    )
    if current_run_id is not None:
        file_q = file_q.filter(InvoiceRun.id != current_run_id)
    dup_file_run = file_q.order_by(InvoiceRun.id.asc()).first()

    matching_inv_run = None
    if vendor_id is not None and invoice_number:
        inv_q = db.query(InvoiceRun).filter(
            InvoiceRun.vendor_id == vendor_id,
            InvoiceRun.invoice_number == invoice_number.strip(),
            InvoiceRun.status.in_(["APPROVED", "NEEDS_REVIEW"]),
        )
        if current_run_id is not None:
            inv_q = inv_q.filter(InvoiceRun.id != current_run_id)
        matching_inv_run = inv_q.order_by(InvoiceRun.id.asc()).first()

    return DuplicateContext(
        duplicate_file_run_id=dup_file_run.id if dup_file_run else None,
        matching_invoice_run_id=matching_inv_run.id if matching_inv_run else None,
        matching_content_fingerprint=matching_inv_run.content_fingerprint if matching_inv_run else None,
        current_content_fingerprint=current_content_fingerprint,
    )


def recommend_next_action(result: DecisionResult) -> str:
    if result.status == DecisionStatus.APPROVED:
        return "Eligible for further payment processing, subject to any required goods receipt and payment controls."
    if result.status == DecisionStatus.REJECTED:
        first_reason = result.reasons[0] if result.reasons else ""
        if "already processed" in first_reason.lower() or "duplicate" in first_reason.lower():
            return "Archive as duplicate; do not pay and notify AP if submitted in error."
        if "currency" in first_reason.lower():
            return "Return invoice to vendor to reissue in the PO currency."
        if "exceeds po" in first_reason.lower() or "closed" in first_reason.lower():
            return "Reject invoice and request a PO amendment or revised invoice from the vendor."
        return "Reject invoice and notify vendor with the validation failure reason."
    # NEEDS_REVIEW
    return "Route to AP specialist to verify flagged fields, discrepancies, or supporting documents."


def apply_decision_atomically(
    db: Session,
    run_id: int,
    invoice: ExtractedInvoice,
    tolerance: ToleranceConfig = ToleranceConfig(),
    before_commit_hook=None,
) -> DecisionResult:
    """
    Validate an invoice run and atomically persist results + PO balance update.
    Uses SQLite BEGIN IMMEDIATE so concurrent runs cannot double-spend a PO balance.
    Only APPROVED invoices consume PO balance.
    """
    with immediate_transaction(db):
        run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).one()

        db.add(
            ExecutionStageEvent(
                run_id=run.id,
                stage="VALIDATION",
                status="STARTED",
                message="Evaluating deterministic validation rules.",
            )
        )

        # Resolve vendor and PO inside the write lock
        vendor = None
        if invoice.vendor_name.value:
            norm_vendor = normalize_name(str(invoice.vendor_name.value))
            vendor = db.query(Vendor).filter(Vendor.normalized_name == norm_vendor).first()

        po = None
        if invoice.po_number.value:
            po = (
                db.query(PurchaseOrder)
                .filter(PurchaseOrder.po_number == str(invoice.po_number.value).strip())
                .first()
            )

        po_context = None
        if po is not None:
            po_context = POContext(
                po_number=po.po_number,
                vendor_name=po.vendor.name,
                vendor_normalized_name=po.vendor.normalized_name,
                vendor_status=po.vendor.status,
                po_status=po.status,
                total_amount_cents=po.total_amount_cents,
                invoiced_amount_cents=po.invoiced_amount_cents,
                currency=po.currency,
                line_items=[
                    POLineItemContext(
                        description=li.description,
                        quantity=li.quantity,
                        unit_price_cents=li.unit_price_cents,
                        line_total_cents=li.line_total_cents,
                    )
                    for li in po.line_items
                ],
            )

        content_fp = compute_content_fingerprint(invoice)
        duplicates = find_duplicate_context(
            db=db,
            file_hash=run.file_hash,
            vendor_id=vendor.id if vendor else None,
            invoice_number=str(invoice.invoice_number.value) if invoice.invoice_number.value else None,
            current_run_id=run.id,
            current_content_fingerprint=content_fp,
        )

        result = evaluate_invoice_decision(
            invoice=invoice,
            po=po_context,
            duplicates=duplicates,
            tolerance=tolerance,
        )

        # Persist explainable validation checks
        for check in result.checks:
            db.add(
                ValidationResult(
                    run_id=run.id,
                    rule_evaluated=check.rule_evaluated,
                    observed_value=check.observed_value,
                    expected_value=check.expected_value,
                    outcome=check.outcome.value,
                    reason=check.reason,
                )
            )

        # Update run fields
        run.content_fingerprint = content_fp
        run.vendor_id = vendor.id if vendor else None
        run.po_id = po.id if po else None
        run.currency = (invoice.currency.value or "").strip().upper() or None
        run.invoice_number = str(invoice.invoice_number.value).strip() if invoice.invoice_number.value else None
        run.invoice_date = str(invoice.invoice_date.value).strip() if invoice.invoice_date.value else None
        run.subtotal_cents = to_cents(invoice.subtotal.value) if invoice.subtotal.value is not None else None
        run.tax_amount_cents = to_cents(invoice.tax_amount.value) if invoice.tax_amount.value is not None else None
        run.total_amount_cents = to_cents(invoice.total_amount.value) if invoice.total_amount.value is not None else None
        run.extraction_confidence = str(invoice.overall_confidence)
        if invoice.extraction_method:
            run.extraction_method = invoice.extraction_method
        run.extracted_payload = invoice.model_dump(mode="json")
        run.status = result.status.value
        run.current_stage = "Recording decision"
        run.decision_reasons = result.reasons
        run.recommended_next_action = recommend_next_action(result)
        run.completed_at = datetime.now(timezone.utc)

        # Record PO balance before & after (only APPROVED consumes balance)
        if po is not None:
            run.po_balance_before_cents = po.remaining_balance_cents
            if result.status == DecisionStatus.APPROVED and run.total_amount_cents is not None:
                po.invoiced_amount_cents += run.total_amount_cents
                if po.invoiced_amount_cents >= po.total_amount_cents:
                    po.status = "CLOSED"
                else:
                    po.status = "PARTIALLY_INVOICED"
            run.po_balance_after_cents = po.remaining_balance_cents

        db.add(
            ExecutionStageEvent(
                run_id=run.id,
                stage="VALIDATION",
                status="COMPLETED",
                message=f"Decision reached: {result.status.value}",
            )
        )

        # Optional hook used by rollback test to simulate a failure midway
        if before_commit_hook is not None:
            before_commit_hook()

        return result
