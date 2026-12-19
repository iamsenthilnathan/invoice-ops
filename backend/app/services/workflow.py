import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Callable, Optional

from sqlalchemy.orm import Session, sessionmaker

from app.config import ToleranceConfig
from app.db.models import ExecutionStageEvent, InvoiceRun, PurchaseOrder, ToleranceSetting, Vendor
from app.db.seed import normalize_name
from app.services.extractor import extract_invoice_structured, verify_evidence_against_text
from app.services.run_service import (
    apply_decision_atomically,
    compute_content_fingerprint,
    find_duplicate_context,
)
from app.services.text_extractor import extract_text_from_pdf


def _record_stage(
    db: Session,
    run_id: int,
    stage: str,
    status: str,
    message: str,
    duration_ms: Optional[int] = None,
) -> None:
    run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).first()
    if run is not None:
        run.current_stage = stage
    db.add(
        ExecutionStageEvent(
            run_id=run_id,
            stage=stage,
            status=status,
            message=message,
            duration_ms=duration_ms,
        )
    )
    db.commit()


def _load_tolerance(db: Session) -> ToleranceConfig:
    row = db.query(ToleranceSetting).order_by(ToleranceSetting.id.asc()).first()
    if row is None:
        return ToleranceConfig()
    return ToleranceConfig(
        amount_variance_pct=Decimal(row.amount_variance_pct),
        amount_variance_abs=(Decimal(row.amount_variance_abs_cents) / Decimal("100")),
        tax_variance_pct=Decimal(row.tax_variance_pct),
        min_extraction_confidence=Decimal(row.min_extraction_confidence),
    )


def execute_invoice_workflow(
    run_id: int,
    file_bytes: bytes,
    session_factory: sessionmaker,
    text_extractor_fn: Callable = extract_text_from_pdf,
) -> None:
    """
    Execute the full invoice-to-decision workflow in the background.
    Records genuine stage events, timestamps, and durations with zero artificial delays.
    """
    overall_start = time.perf_counter()
    current_stage = "Reading document"

    with session_factory() as db:
        try:
            # 1. Reading document (native PyMuPDF + OCR fallback)
            current_stage = "Reading document"
            t0 = time.perf_counter()
            _record_stage(db, run_id, current_stage, "STARTED", "Extracting text from PDF (native text with OCR fallback).")
            text_result = text_extractor_fn(file_bytes)
            dur = int((time.perf_counter() - t0) * 1000)
            run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).one()
            run.extraction_method = text_result.method
            _record_stage(
                db,
                run_id,
                current_stage,
                "COMPLETED",
                f"Extracted {len(text_result.pages)} page(s) using method '{text_result.method}'.",
                duration_ms=dur,
            )

            # 2. Extracting information (LLM when configured, else deterministic fallback)
            current_stage = "Extracting information"
            t0 = time.perf_counter()
            _record_stage(db, run_id, current_stage, "STARTED", "Structuring invoice fields with source evidence.")
            invoice = extract_invoice_structured(text_result)
            dur = int((time.perf_counter() - t0) * 1000)
            _record_stage(
                db,
                run_id,
                current_stage,
                "COMPLETED",
                f"Structured extraction complete via '{invoice.extraction_method}' ({len(invoice.line_items)} line item(s)).",
                duration_ms=dur,
            )

            # 3. Verifying extracted data against document text
            current_stage = "Verifying extracted data"
            t0 = time.perf_counter()
            _record_stage(db, run_id, current_stage, "STARTED", "Grounding extracted fields against verbatim document text.")
            invoice = verify_evidence_against_text(invoice, text_result.full_text)
            dur = int((time.perf_counter() - t0) * 1000)
            warn_count = len(invoice.warnings)
            _record_stage(
                db,
                run_id,
                current_stage,
                "COMPLETED",
                f"Evidence verification complete ({warn_count} warning(s)).",
                duration_ms=dur,
            )

            # 4. Matching purchase order
            current_stage = "Matching purchase order"
            t0 = time.perf_counter()
            _record_stage(db, run_id, current_stage, "STARTED", "Looking up referenced purchase order and vendor.")
            po = None
            vendor = None
            if invoice.po_number.value:
                po = (
                    db.query(PurchaseOrder)
                    .filter(PurchaseOrder.po_number == str(invoice.po_number.value).strip())
                    .first()
                )
            if invoice.vendor_name.value:
                vendor = (
                    db.query(Vendor)
                    .filter(Vendor.normalized_name == normalize_name(str(invoice.vendor_name.value)))
                    .first()
                )
            dur = int((time.perf_counter() - t0) * 1000)
            match_msg = f"Matched PO '{po.po_number}'." if po else f"PO '{invoice.po_number.value}' not found or missing."
            _record_stage(db, run_id, current_stage, "COMPLETED", match_msg, duration_ms=dur)

            # 5. Checking duplicates
            current_stage = "Checking duplicates"
            t0 = time.perf_counter()
            _record_stage(db, run_id, current_stage, "STARTED", "Checking file hash and (vendor, invoice_number) history.")
            content_fp = compute_content_fingerprint(invoice)
            run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).one()
            dups = find_duplicate_context(
                db=db,
                file_hash=run.file_hash,
                vendor_id=vendor.id if vendor else None,
                invoice_number=str(invoice.invoice_number.value) if invoice.invoice_number.value else None,
                current_run_id=run_id,
                current_content_fingerprint=content_fp,
            )
            dur = int((time.perf_counter() - t0) * 1000)
            if dups.duplicate_file_run_id:
                dup_msg = f"Duplicate file hash matched run #{dups.duplicate_file_run_id}."
            elif dups.matching_invoice_run_id:
                dup_msg = f"Matching vendor/invoice number found in run #{dups.matching_invoice_run_id}."
            else:
                dup_msg = "No duplicates detected."
            _record_stage(db, run_id, current_stage, "COMPLETED", dup_msg, duration_ms=dur)

            # 6. Applying business rules (atomic transaction with BEGIN IMMEDIATE)
            current_stage = "Applying business rules"
            t0 = time.perf_counter()
            tolerance = _load_tolerance(db)
            db.commit()  # ensure clean transaction boundary before BEGIN IMMEDIATE
            result = apply_decision_atomically(
                db=db,
                run_id=run_id,
                invoice=invoice,
                tolerance=tolerance,
            )
            dur = int((time.perf_counter() - t0) * 1000)
            _record_stage(
                db,
                run_id,
                current_stage,
                "COMPLETED",
                f"Evaluated {len(result.checks)} rule(s); decision={result.status.value}.",
                duration_ms=dur,
            )

            # 7. Recording decision
            total_ms = int((time.perf_counter() - overall_start) * 1000)
            run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).one()
            run.duration_ms = total_ms
            run.completed_at = datetime.now(timezone.utc)
            _record_stage(
                db,
                run_id,
                "Recording decision",
                "COMPLETED",
                f"Final decision '{result.status.value}' recorded in {total_ms} ms.",
                duration_ms=total_ms,
            )

        except Exception as exc:
            db.rollback()
            total_ms = int((time.perf_counter() - overall_start) * 1000)
            run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).first()
            if run is not None:
                run.status = "FAILED"
                run.current_stage = current_stage
                run.error_message = f"{type(exc).__name__}: {exc}"
                run.recommended_next_action = "Inspect the error details, resolve the document or system issue, and re-upload."
                run.duration_ms = total_ms
                run.completed_at = datetime.now(timezone.utc)
            db.add(
                ExecutionStageEvent(
                    run_id=run_id,
                    stage=current_stage,
                    status="FAILED",
                    message=f"{type(exc).__name__}: {exc}",
                    duration_ms=total_ms,
                )
            )
            db.commit()
