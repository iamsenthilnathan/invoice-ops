import threading
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun, PurchaseOrder, ValidationResult
from app.db.seed import seed_database
from app.schemas.decision import DecisionStatus
from app.schemas.invoice import ExtractedField, ExtractedInvoice, InvoiceLineItem
from app.services.run_service import apply_decision_atomically


def make_invoice(vendor: str, inv_num: str, po_num: str, total: str) -> ExtractedInvoice:
    amt = Decimal(total)
    if po_num == "PO-2026-1002":
        line = InvoiceLineItem(description="Standing Desk Converters", quantity=Decimal("2"), unit_price=Decimal("250.00"), line_total=Decimal("500.00"))
    else:
        qty = (amt / Decimal("800.00")).quantize(Decimal("0.01")) if amt % Decimal("800.00") == 0 else Decimal("1")
        unit = Decimal("800.00") if amt % Decimal("800.00") == 0 else amt
        if amt <= Decimal("8000.00") and amt in (Decimal("1000.00"), Decimal("2000.00"), Decimal("2500.00"), Decimal("3000.00"), Decimal("6000.00")):
            # Use Enterprise Cloud Compute - Q4 with matching unit price ($800) only when divisible; else use Managed Database Hosting ($500)
            if amt % Decimal("500.00") == 0 and amt <= Decimal("2000.00"):
                line = InvoiceLineItem(description="Managed Database Hosting", quantity=amt / Decimal("500.00"), unit_price=Decimal("500.00"), line_total=amt)
            else:
                line = InvoiceLineItem(description="Enterprise Cloud Compute - Q4", quantity=amt / Decimal("800.00"), unit_price=Decimal("800.00"), line_total=amt)
        else:
            line = InvoiceLineItem(description="Enterprise Cloud Compute - Q4", quantity=qty, unit_price=unit, line_total=amt)
    return ExtractedInvoice(
        vendor_name=ExtractedField(value=vendor, confidence=Decimal("0.95"), evidence="Header"),
        invoice_number=ExtractedField(value=inv_num, confidence=Decimal("0.95"), evidence="Inv #"),
        invoice_date=ExtractedField(value="2026-12-10", confidence=Decimal("0.95"), evidence="Date"),
        po_number=ExtractedField(value=po_num, confidence=Decimal("0.95"), evidence="PO Ref"),
        subtotal=ExtractedField(value=amt, confidence=Decimal("0.95"), evidence="Subtotal"),
        tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="Tax"),
        total_amount=ExtractedField(value=amt, confidence=Decimal("0.95"), evidence="Total"),
        line_items=[line],
        overall_confidence=Decimal("0.95"),
    )


def setup_db(tmp_path):
    db_path = tmp_path / "integration.db"
    url = f"sqlite:///{db_path}"
    engine = create_sqlite_engine(url)
    run_migrations(engine)
    SessionFactory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    with SessionFactory() as db:
        seed_database(db)
    return url, engine, SessionFactory


def test_same_invoice_number_from_different_vendors_both_approved(tmp_path):
    _, engine, SessionFactory = setup_db(tmp_path)
    try:
        with SessionFactory() as db:
            run1 = InvoiceRun(file_name="acme_001.pdf", file_hash="hash_acme_001", status="PROCESSING")
            run2 = InvoiceRun(file_name="apex_001.pdf", file_hash="hash_apex_001", status="PROCESSING")
            db.add_all([run1, run2])
            db.commit()
            id1, id2 = run1.id, run2.id

        inv1 = make_invoice("Acme Cloud Services Inc.", "INV-SHARED-100", "PO-2026-1001", "1000.00")
        inv2 = make_invoice("Apex Office Supplies LLC", "INV-SHARED-100", "PO-2026-1002", "500.00")

        with SessionFactory() as db:
            res1 = apply_decision_atomically(db, id1, inv1)
        with SessionFactory() as db:
            res2 = apply_decision_atomically(db, id2, inv2)

        assert res1.status == DecisionStatus.APPROVED
        assert res2.status == DecisionStatus.APPROVED
    finally:
        engine.dispose()


def test_reupload_previously_failed_invoice_is_approved(tmp_path):
    _, engine, SessionFactory = setup_db(tmp_path)
    try:
        with SessionFactory() as db:
            failed_run = InvoiceRun(
                file_name="inv_retry.pdf",
                file_hash="hash_same_file_retry",
                status="FAILED",
                current_stage="EXTRACTING",
            )
            retry_run = InvoiceRun(
                file_name="inv_retry.pdf",
                file_hash="hash_same_file_retry",
                status="PROCESSING",
                current_stage="UPLOADED",
            )
            db.add_all([failed_run, retry_run])
            db.commit()
            retry_id = retry_run.id

        inv = make_invoice("Acme Cloud Services Inc.", "INV-RETRY-01", "PO-2026-1001", "2000.00")
        with SessionFactory() as db:
            res = apply_decision_atomically(db, retry_id, inv)

        assert res.status == DecisionStatus.APPROVED
    finally:
        engine.dispose()


def test_concurrent_invoices_competing_for_po_balance(tmp_path):
    # PO-2026-1001 has $10,000.00 total, $0.00 invoiced.
    # Two concurrent $6,000.00 invoices compete for it -> exactly 1 APPROVED, 1 REJECTED.
    _, engine, SessionFactory = setup_db(tmp_path)
    try:
        with SessionFactory() as db:
            r1 = InvoiceRun(file_name="c1.pdf", file_hash="hash_concurrent_1", status="PROCESSING")
            r2 = InvoiceRun(file_name="c2.pdf", file_hash="hash_concurrent_2", status="PROCESSING")
            db.add_all([r1, r2])
            db.commit()
            run_ids = [r1.id, r2.id]

        invoices = [
            make_invoice("Acme Cloud Services Inc.", "INV-CONC-1", "PO-2026-1001", "6000.00"),
            make_invoice("Acme Cloud Services Inc.", "INV-CONC-2", "PO-2026-1001", "6000.00"),
        ]

        barrier = threading.Barrier(2)
        results = []
        errors = []
        lock = threading.Lock()

        def worker(run_id, inv):
            with SessionFactory() as db:
                try:
                    barrier.wait()
                    res = apply_decision_atomically(db, run_id, inv)
                    with lock:
                        results.append(res.status)
                except Exception as exc:
                    with lock:
                        errors.append(exc)

        t1 = threading.Thread(target=worker, args=(run_ids[0], invoices[0]))
        t2 = threading.Thread(target=worker, args=(run_ids[1], invoices[1]))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert not errors, f"Unexpected errors during concurrent execution: {errors}"
        assert results.count(DecisionStatus.APPROVED) == 1
        assert results.count(DecisionStatus.REJECTED) == 1

        with SessionFactory() as db:
            po = db.query(PurchaseOrder).filter_by(po_number="PO-2026-1001").one()
            assert po.invoiced_amount_cents == 600000
            assert po.remaining_balance_cents == 400000
            assert po.status == "PARTIALLY_INVOICED"
    finally:
        engine.dispose()


def test_database_persistence_across_restarts(tmp_path):
    url, engine, SessionFactory = setup_db(tmp_path)
    with SessionFactory() as db:
        r = InvoiceRun(file_name="persist.pdf", file_hash="hash_persist_1", status="PROCESSING")
        db.add(r)
        db.commit()
        run_id = r.id

    inv = make_invoice("Acme Cloud Services Inc.", "INV-PERSIST-1", "PO-2026-1001", "3000.00")
    with SessionFactory() as db:
        res = apply_decision_atomically(db, run_id, inv)
        assert res.status == DecisionStatus.APPROVED

    # Simulate process restart
    engine.dispose()

    new_engine = create_sqlite_engine(url)
    NewSession = sessionmaker(bind=new_engine, future=True)
    try:
        with NewSession() as db:
            run = db.query(InvoiceRun).filter_by(id=run_id).one()
            assert run.status == "APPROVED"
            assert run.total_amount_cents == 300000
            po = db.query(PurchaseOrder).filter_by(po_number="PO-2026-1001").one()
            assert po.invoiced_amount_cents == 300000
            assert po.status == "PARTIALLY_INVOICED"
            assert db.query(ValidationResult).filter_by(run_id=run_id).count() >= 4
    finally:
        new_engine.dispose()


def test_transaction_rollback_on_midway_failure(tmp_path):
    _, engine, SessionFactory = setup_db(tmp_path)
    try:
        with SessionFactory() as db:
            r = InvoiceRun(file_name="rollback.pdf", file_hash="hash_rollback_1", status="PROCESSING")
            db.add(r)
            db.commit()
            run_id = r.id

        def boom():
            raise RuntimeError("Simulated crash before commit")

        inv = make_invoice("Acme Cloud Services Inc.", "INV-RB-1", "PO-2026-1001", "2500.00")
        with SessionFactory() as db:
            with pytest.raises(RuntimeError, match="Simulated crash before commit"):
                apply_decision_atomically(db, run_id, inv, before_commit_hook=boom)

        with SessionFactory() as db:
            po = db.query(PurchaseOrder).filter_by(po_number="PO-2026-1001").one()
            assert po.invoiced_amount_cents == 0
            assert po.status == "OPEN"
            run = db.query(InvoiceRun).filter_by(id=run_id).one()
            assert run.status == "PROCESSING"
            assert db.query(ValidationResult).filter_by(run_id=run_id).count() == 0
    finally:
        engine.dispose()
