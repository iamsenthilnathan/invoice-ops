from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun
from app.db.seed import seed_database
from app.main import create_app
from app.services.workflow import execute_invoice_workflow


PDF_DIR = Path(__file__).resolve().parent.parent / "test_pdfs"


def make_test_client(tmp_path):
    db_path = tmp_path / "api_test.db"
    upload_dir = tmp_path / "uploads"
    engine = create_sqlite_engine(f"sqlite:///{db_path}")
    run_migrations(engine)
    SessionFactory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    with SessionFactory() as db:
        seed_database(db)
    app = create_app(
        custom_engine=engine,
        custom_session_factory=SessionFactory,
        custom_upload_dir=upload_dir,
    )
    return TestClient(app), engine, SessionFactory


def test_health_and_purchase_orders(tmp_path):
    client, engine, _ = make_test_client(tmp_path)
    try:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"
        assert r.json()["database"] == "connected"

        pos = client.get("/api/purchase-orders")
        assert pos.status_code == 200
        data = pos.json()
        assert len(data) == 4

        po1 = client.get(f"/api/purchase-orders/{data[0]['id']}")
        assert po1.status_code == 200
        assert len(po1.json()["line_items"]) == 2

        assert client.get("/api/purchase-orders/99999").status_code == 404
    finally:
        engine.dispose()


def test_upload_workflow_runs_and_dashboard_summary(tmp_path):
    client, engine, _ = make_test_client(tmp_path)
    try:
        # 1. Clean digital invoice -> APPROVED
        clean_bytes = (PDF_DIR / "01_clean_digital.pdf").read_bytes()
        resp = client.post(
            "/api/invoices/upload",
            files={"file": ("01_clean_digital.pdf", clean_bytes, "application/pdf")},
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["status"] == "PROCESSING"
        run1_id = body["run_id"]

        # TestClient runs BackgroundTasks before returning, so run is now complete
        detail = client.get(f"/api/runs/{run1_id}").json()
        assert detail["status"] == "APPROVED"
        assert detail["po_number"] == "PO-2026-1001"
        assert detail["po_balance_before_cents"] == 1000000
        assert detail["po_balance_after_cents"] == 600000
        assert detail["extraction_method"] is not None
        assert detail["recommended_next_action"]
        assert detail["plain_language_explanation"]
        assert len(detail["validation_results"]) >= 5

        events = client.get(f"/api/runs/{run1_id}/events").json()
        stages = {e["stage"] for e in events}
        for expected_stage in (
            "Received",
            "Reading document",
            "Extracting information",
            "Verifying extracted data",
            "Matching purchase order",
            "Checking duplicates",
            "Applying business rules",
            "Recording decision",
        ):
            assert expected_stage in stages

        # 2. Duplicate under different filename -> REJECTED
        dup_bytes = (PDF_DIR / "04_duplicate_renamed.pdf").read_bytes()
        resp2 = client.post(
            "/api/invoices/upload",
            files={"file": ("04_duplicate_renamed.pdf", dup_bytes, "application/pdf")},
        )
        assert resp2.status_code == 202
        detail2 = client.get(f"/api/runs/{resp2.json()['run_id']}").json()
        assert detail2["status"] == "REJECTED"
        assert detail2["po_balance_after_cents"] == detail2["po_balance_before_cents"]

        # 3. Missing PO -> NEEDS_REVIEW
        miss_bytes = (PDF_DIR / "03_missing_po.pdf").read_bytes()
        resp3 = client.post(
            "/api/invoices/upload",
            files={"file": ("03_missing_po.pdf", miss_bytes, "application/pdf")},
        )
        assert resp3.status_code == 202
        detail3 = client.get(f"/api/runs/{resp3.json()['run_id']}").json()
        assert detail3["status"] == "NEEDS_REVIEW"

        # 4. List runs & status filter
        all_runs = client.get("/api/runs").json()
        assert len(all_runs) == 3
        approved_runs = client.get("/api/runs?status=APPROVED").json()
        assert len(approved_runs) == 1

        # 5. Dashboard summary reflects persisted data
        summary = client.get("/api/dashboard/summary").json()
        assert summary["total_invoices_processed"] == 3
        assert summary["approved_count"] == 1
        assert summary["rejected_count"] == 1
        assert summary["needs_review_count"] == 1
        assert summary["approved_value_by_currency_cents"] == {"USD": 400000}
        assert summary["median_processing_duration_ms"] is not None
        assert summary["automatic_decision_rate"] == round(2 / 3, 4)
        assert summary["review_reasons_breakdown"].get("CRITICAL_FIELDS_EXTRACTION") == 1

        # 6. Secure document retrieval returns exact PDF bytes inline
        doc_resp = client.get(f"/api/runs/{run1_id}/document")
        assert doc_resp.status_code == 200
        assert doc_resp.headers["content-type"] == "application/pdf"
        assert doc_resp.content == clean_bytes
    finally:
        engine.dispose()


def test_document_endpoint_blocks_path_traversal(tmp_path):
    client, engine, SessionFactory = make_test_client(tmp_path)
    try:
        outside_file = tmp_path / "secret.pdf"
        outside_file.write_bytes(b"%PDF-1.4 secret")
        with SessionFactory() as db:
            run = InvoiceRun(
                file_name="secret.pdf",
                file_hash="hash_outside_1",
                document_path=str(outside_file),
                status="APPROVED",
                current_stage="Recording decision",
            )
            db.add(run)
            db.commit()
            run_id = run.id

        r = client.get(f"/api/runs/{run_id}/document")
        assert r.status_code == 403
    finally:
        engine.dispose()


def test_invalid_uploads_return_4xx(tmp_path):
    client, engine, _ = make_test_client(tmp_path)
    try:
        r_txt = client.post(
            "/api/invoices/upload",
            files={"file": ("notes.txt", b"hello", "text/plain")},
        )
        assert r_txt.status_code == 400

        r_bad = client.post(
            "/api/invoices/upload",
            files={"file": ("broken.pdf", b"%PDF-1.4 garbage", "application/pdf")},
        )
        assert r_bad.status_code == 422

        assert client.get("/api/runs/99999").status_code == 404
        assert client.get("/api/runs/99999/events").status_code == 404
    finally:
        engine.dispose()


def test_workflow_records_operational_ocr_failure(tmp_path):
    client, engine, SessionFactory = make_test_client(tmp_path)
    try:
        with SessionFactory() as db:
            run = InvoiceRun(file_name="boom.pdf", file_hash="hash_boom_1", status="PROCESSING", current_stage="Received")
            db.add(run)
            db.commit()
            run_id = run.id

        def failing_ocr(_bytes):
            raise RuntimeError("OCR engine out of memory")

        execute_invoice_workflow(
            run_id=run_id,
            file_bytes=b"%PDF-1.4 dummy",
            session_factory=SessionFactory,
            text_extractor_fn=failing_ocr,
        )

        detail = client.get(f"/api/runs/{run_id}").json()
        assert detail["status"] == "FAILED"
        assert "OCR engine out of memory" in detail["error_message"]
        events = client.get(f"/api/runs/{run_id}/events").json()
        assert any(e["status"] == "FAILED" and e["stage"] == "Reading document" for e in events)
    finally:
        engine.dispose()
