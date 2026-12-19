"""
Process real synthetic test PDFs through the actual ingestion, extraction,
and decision pipeline so the local database has realistic runs for UI review.
Does NOT hardcode any decisions or outcomes.
"""
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import SessionLocal, engine
from app.db.migrations import run_migrations
from app.db.models import ExecutionStageEvent, InvoiceRun
from app.db.seed import seed_database
from app.services.pdf_ingestion import ingest_pdf_from_path
from app.services.workflow import execute_invoice_workflow


PDF_DIR = BACKEND_DIR / "test_pdfs"
UPLOAD_DIR = BACKEND_DIR / "uploads"

# Process a diverse subset representing APPROVED, NEEDS_REVIEW, REJECTED, OCR, and MIXED
DEMO_PDFS = [
    "01_clean_digital.pdf",
    "02_scanned_invoice.pdf",
    "03_missing_po.pdf",
    "04_duplicate_renamed.pdf",
    "05_same_inv_modified.pdf",
    "06_split_exceeds_po.pdf",
    "07_bad_line_qty.pdf",
    "08_currency_mismatch.pdf",
    "09_inconsistent_math.pdf",
    "10_multipage_invoice.pdf",
]


def main() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    run_migrations(engine)

    with SessionLocal() as db:
        seed_database(db)
        if db.query(InvoiceRun).count() > 0:
            print(f"Database already has {db.query(InvoiceRun).count()} runs; skipping.")
            return

    for file_name in DEMO_PDFS:
        pdf_path = PDF_DIR / file_name
        if not pdf_path.exists():
            print(f"Missing {pdf_path}, skipping.")
            continue
        ingested = ingest_pdf_from_path(pdf_path)
        stored_path = UPLOAD_DIR / f"{ingested.file_hash[:16]}_{ingested.file_name}"
        stored_path.write_bytes(ingested.raw_bytes)

        with SessionLocal() as db:
            run = InvoiceRun(
                file_name=ingested.file_name,
                file_hash=ingested.file_hash,
                document_path=str(stored_path),
                status="PROCESSING",
                current_stage="Received",
            )
            db.add(run)
            db.flush()
            db.add(
                ExecutionStageEvent(
                    run_id=run.id,
                    stage="Received",
                    status="COMPLETED",
                    message=f"Validated PDF '{ingested.file_name}' ({ingested.page_count} page(s)).",
                    duration_ms=0,
                )
            )
            db.commit()
            run_id = run.id

        execute_invoice_workflow(run_id=run_id, file_bytes=ingested.raw_bytes, session_factory=SessionLocal)
        with SessionLocal() as db:
            done = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).one()
            print(f"Run #{done.id}: {done.file_name} -> {done.status} ({done.extraction_method})")


if __name__ == "__main__":
    main()
