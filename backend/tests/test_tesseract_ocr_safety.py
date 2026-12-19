import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.migrations import run_migrations
from app.db.models import InvoiceRun, PurchaseOrder
from app.db.seed import seed_database
from app.services import text_extractor
from app.services.workflow import execute_invoice_workflow

DEMO_SCANNED = Path(__file__).resolve().parent.parent / "demo_invoices" / "demo_05_scanned_ocr.pdf"


def test_tesseract_mode_never_loads_rapidocr(monkeypatch):
    monkeypatch.setenv("OCR_ENGINE", "tesseract")
    with (
        patch.object(text_extractor.shutil, "which", return_value=None),
        patch.object(text_extractor, "_get_ocr_engine", side_effect=AssertionError("RapidOCR must not load in tesseract mode")),
    ):
        with pytest.raises(RuntimeError, match="tesseract"):
            text_extractor.extract_text_from_pdf(DEMO_SCANNED.read_bytes())


def test_ocr_timeout_fails_safely_without_approval(monkeypatch, tmp_path):
    monkeypatch.setenv("OCR_ENGINE", "tesseract")
    db_file = tmp_path / "ocr_timeout.db"
    eng = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng)
    run_migrations(eng)
    with Session() as db:
        seed_database(db)
        po_before = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == "PO-2026-1002").first().invoiced_amount_cents
        run = InvoiceRun(
            file_name="demo_05_scanned_ocr.pdf",
            file_hash="timeout-test-hash",
            status="PROCESSING",
            current_stage="Received",
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        run_id = run.id

    with (
        patch.object(text_extractor.shutil, "which", return_value="/usr/bin/tesseract"),
        patch.object(text_extractor.subprocess, "run", side_effect=subprocess.TimeoutExpired(cmd=["tesseract"], timeout=25)),
        patch.object(text_extractor, "_get_ocr_engine", side_effect=AssertionError("RapidOCR must not load on timeout")),
    ):
        execute_invoice_workflow(run_id, DEMO_SCANNED.read_bytes(), Session)

    with Session() as db:
        finished = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).first()
        assert finished.status == "FAILED"
        assert "timed out" in (finished.error_message or "").lower()
        po_after = db.query(PurchaseOrder).filter(PurchaseOrder.po_number == "PO-2026-1002").first().invoiced_amount_cents
        assert po_after == po_before

    eng.dispose()
