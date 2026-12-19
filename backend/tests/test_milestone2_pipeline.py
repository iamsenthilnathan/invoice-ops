import json
import threading
from decimal import Decimal
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy.orm import sessionmaker

from app.config import ToleranceConfig
from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun, PurchaseOrder
from app.db.seed import normalize_name, seed_database
from app.schemas.decision import DecisionStatus
from app.schemas.invoice import (
    ExtractedField,
    ExtractedInvoice,
    FieldStatus,
    InvoiceLineItem,
)
from app.services.decision_engine import (
    DuplicateContext,
    POContext,
    POLineItemContext,
    evaluate_invoice_decision,
)
from app.services.extractor import (
    DeterministicInvoiceExtractor,
    LLMInvoiceExtractor,
    extract_invoice_structured,
    verify_evidence_against_text,
)
from app.services.pdf_ingestion import (
    FileSizeError,
    InvalidFileTypeError,
    PDFCorruptedError,
    PDFPasswordProtectedError,
    ingest_pdf_from_path,
    validate_and_ingest_pdf,
)
from app.services.run_service import apply_decision_atomically
from app.services.text_extractor import PageText, TextExtractionResult, extract_text_from_pdf


def setup_db(tmp_path):
    db_path = tmp_path / "m2.db"
    engine = create_sqlite_engine(f"sqlite:///{db_path}")
    run_migrations(engine)
    SessionFactory = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    with SessionFactory() as db:
        seed_database(db)
    return engine, SessionFactory


# ---------------------------------------------------------------------------
# 1. PDF Ingestion Validation
# ---------------------------------------------------------------------------
def test_ingestion_rejects_empty_file():
    with pytest.raises(FileSizeError):
        validate_and_ingest_pdf(b"", "empty.pdf")


def test_ingestion_rejects_wrong_extension():
    with pytest.raises(InvalidFileTypeError):
        validate_and_ingest_pdf(b"%PDF-1.4 dummy", "invoice.txt")


def test_ingestion_rejects_invalid_magic_bytes():
    with pytest.raises(InvalidFileTypeError):
        validate_and_ingest_pdf(b"not a pdf at all", "fake.pdf")


def test_ingestion_rejects_corrupted_pdf():
    with pytest.raises(PDFCorruptedError):
        validate_and_ingest_pdf(b"%PDF-1.4 corrupted garbage bytes", "corrupt.pdf")


def test_ingestion_rejects_password_protected_pdf():
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Secret Invoice")
    encrypted_bytes = doc.tobytes(
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="secret",
        owner_pw="owner",
    )
    doc.close()

    with pytest.raises(PDFPasswordProtectedError):
        validate_and_ingest_pdf(encrypted_bytes, "locked.pdf")


# ---------------------------------------------------------------------------
# 2. Strengthened Business Rules & Evidence Verification
# ---------------------------------------------------------------------------
def test_currency_mismatch_is_rejected():
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="v"),
        invoice_number=ExtractedField(value="INV-CUR-1", confidence=Decimal("0.95"), evidence="i"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="p"),
        currency=ExtractedField(value="EUR", confidence=Decimal("0.95"), evidence="EUR"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.95"), evidence="500.00"),
    )
    po = POContext(
        po_number="PO-2026-1001",
        vendor_name="Acme Cloud Services Inc.",
        vendor_normalized_name=normalize_name("Acme Cloud Services Inc."),
        vendor_status="ACTIVE",
        po_status="OPEN",
        total_amount_cents=1000000,
        invoiced_amount_cents=0,
        currency="USD",
    )
    res = evaluate_invoice_decision(inv, po, DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.REJECTED
    assert any(c.rule_evaluated == "CURRENCY_MATCH" and c.outcome == "FAIL" for c in res.checks)


def test_line_item_quantity_exceeded_needs_review():
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="v"),
        invoice_number=ExtractedField(value="INV-LI-1", confidence=Decimal("0.95"), evidence="i"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="p"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="USD"),
        subtotal=ExtractedField(value=Decimal("3000.00"), confidence=Decimal("0.95"), evidence="3000.00"),
        tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="0.00"),
        total_amount=ExtractedField(value=Decimal("3000.00"), confidence=Decimal("0.95"), evidence="3000.00"),
        line_items=[
            InvoiceLineItem(
                description="Enterprise Cloud Compute - Q4",
                quantity=Decimal("12"),  # exceeds PO qty 10
                unit_price=Decimal("250.00"),
                line_total=Decimal("3000.00"),
            )
        ],
    )
    po = POContext(
        po_number="PO-2026-1001",
        vendor_name="Acme Cloud Services Inc.",
        vendor_normalized_name=normalize_name("Acme Cloud Services Inc."),
        vendor_status="ACTIVE",
        po_status="OPEN",
        total_amount_cents=1000000,
        invoiced_amount_cents=0,
        currency="USD",
        line_items=[
            POLineItemContext(
                description="Enterprise Cloud Compute - Q4",
                quantity=10,
                unit_price_cents=80000,
                line_total_cents=800000,
            )
        ],
    )
    res = evaluate_invoice_decision(inv, po, DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "LINE_ITEM_MATCHING" and c.outcome == "WARN" for c in res.checks)


def test_evidence_gate_downgrades_ungrounded_llm_field():
    doc_text = "Vendor: Acme Cloud Services Inc.\nInvoice Number: INV-999\nTotal Due: $500.00"
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.99"), evidence="Vendor: Acme Cloud Services Inc."),
        invoice_number=ExtractedField(value="INV-999", confidence=Decimal("0.99"), evidence="Invoice Number: INV-999"),
        po_number=ExtractedField(value="PO-HALLUCINATED-9999", confidence=Decimal("0.99"), evidence="PO-HALLUCINATED-9999"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.99"), evidence="Total Due: $500.00"),
    )
    verified = verify_evidence_against_text(inv, doc_text)
    assert verified.po_number.status == FieldStatus.AMBIGUOUS
    assert verified.po_number.confidence <= Decimal("0.40")
    assert verified.vendor_name.status == FieldStatus.VERIFIED


# ---------------------------------------------------------------------------
# 3. Mocked LLM Adapter & Fallback Tests (NOT live LLM calls)
# ---------------------------------------------------------------------------
def test_mocked_llm_failure_falls_back_deterministically():
    class FailingLLM(LLMInvoiceExtractor):
        @property
        def is_configured(self) -> bool:
            return True

        def extract(self, extraction):
            raise RuntimeError("Simulated LLM outage")

    sample_text = (
        "ACME CLOUD SERVICES INC.\n"
        "Invoice Number: INV-FB-1\n"
        "PO Reference: PO-2026-1001\n"
        "Currency: USD\n"
        "Subtotal: $500.00\n"
        "Tax: $0.00\n"
        "Total Due: $500.00\n"
    )
    extraction = TextExtractionResult(
        pages=[PageText(page_number=1, text=sample_text, method="PDF_TEXT", char_count=len(sample_text))],
        full_text=sample_text,
        method="PDF_TEXT",
    )
    inv = extract_invoice_structured(extraction, llm_extractor=FailingLLM())
    assert inv.po_number.value == "PO-2026-1001"
    assert inv.total_amount.value == Decimal("500.00")
    assert any("retained deterministic extraction" in w.lower() for w in inv.warnings)


# ---------------------------------------------------------------------------
# 4. Concurrent Identical Uploads (Duplicate File Hash Race)
# ---------------------------------------------------------------------------
def test_concurrent_identical_uploads_only_one_approved(tmp_path):
    engine, SessionFactory = setup_db(tmp_path)
    try:
        same_hash = "identical_sha256_race_hash"
        with SessionFactory() as db:
            r1 = InvoiceRun(file_name="copy_a.pdf", file_hash=same_hash, status="PROCESSING")
            r2 = InvoiceRun(file_name="copy_b.pdf", file_hash=same_hash, status="PROCESSING")
            db.add_all([r1, r2])
            db.commit()
            run_ids = [r1.id, r2.id]

        inv = ExtractedInvoice(
            vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="v"),
            invoice_number=ExtractedField(value="INV-RACE-1", confidence=Decimal("0.95"), evidence="i"),
            po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="p"),
            currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="USD"),
            subtotal=ExtractedField(value=Decimal("2000.00"), confidence=Decimal("0.95"), evidence="2000.00"),
            tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="0.00"),
            total_amount=ExtractedField(value=Decimal("2000.00"), confidence=Decimal("0.95"), evidence="2000.00"),
            line_items=[
                InvoiceLineItem(
                    description="Managed Database Hosting",
                    quantity=Decimal("4"),
                    unit_price=Decimal("500.00"),
                    line_total=Decimal("2000.00"),
                )
            ],
        )

        # Wait — because both rows start as PROCESSING with the same hash,
        # the production upload handler checks for an existing non-FAILED run BEFORE
        # calling apply_decision_atomically. Here we simulate inserting r2 only if
        # r1 wasn't already visible, OR both running atomically when one is checked at commit:
        # Note: testing the invariant that NEVER both approve and PO balance is consumed at most once.
        barrier = threading.Barrier(2)
        results = []
        lock = threading.Lock()

        def worker(run_id):
            with SessionFactory() as db:
                barrier.wait()
                res = apply_decision_atomically(db, run_id, inv)
                with lock:
                    results.append(res.status)

        t1 = threading.Thread(target=worker, args=(run_ids[0],))
        t2 = threading.Thread(target=worker, args=(run_ids[1],))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

        assert results.count(DecisionStatus.APPROVED) == 1
        assert results.count(DecisionStatus.REJECTED) == 1
        with SessionFactory() as db:
            po = db.query(PurchaseOrder).filter_by(po_number="PO-2026-1001").one()
            assert po.invoiced_amount_cents == 200000
    finally:
        engine.dispose()


# ---------------------------------------------------------------------------
# 5. End-to-End Real PDF Pipeline Against Ground Truth (all 11 PDFs)
# ---------------------------------------------------------------------------
def test_real_pdfs_end_to_end_pipeline_and_accuracy(tmp_path):
    pdf_dir = Path(__file__).resolve().parent.parent / "test_pdfs"
    gt_path = pdf_dir / "ground_truth.json"
    if not gt_path.exists():
        pytest.skip("test_pdfs/ground_truth.json not generated yet")

    ground_truth = json.loads(gt_path.read_text(encoding="utf-8"))
    engine, SessionFactory = setup_db(tmp_path)

    total_fields = 0
    matched_fields = 0
    decision_mismatches = []

    try:
        for file_name in sorted(ground_truth.keys()):
            expected = ground_truth[file_name]
            ingested = ingest_pdf_from_path(pdf_dir / file_name)
            text_res = extract_text_from_pdf(ingested.raw_bytes)
            inv = DeterministicInvoiceExtractor().extract(text_res)

            # Verify mixed/OCR methods fired genuinely
            if file_name == "02_scanned_invoice.pdf":
                assert text_res.method == "OCR"
            elif file_name == "10_multipage_invoice.pdf":
                assert text_res.method == "MIXED"

            # Field-level accuracy comparison
            for key in ("vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "po_number", "currency", "subtotal", "tax_amount", "total_amount"):
                if key not in expected:
                    continue
                total_fields += 1
                actual_field = getattr(inv, key)
                actual_val = str(actual_field.value) if actual_field.value is not None else None
                exp_val = expected[key]
                if actual_val is not None and exp_val is not None and key in ("subtotal", "tax_amount", "total_amount"):
                    if Decimal(actual_val) == Decimal(exp_val):
                        matched_fields += 1
                elif actual_val == exp_val:
                    matched_fields += 1

            with SessionFactory() as db:
                run = InvoiceRun(
                    file_name=ingested.file_name,
                    file_hash=ingested.file_hash,
                    status="PROCESSING",
                    extraction_method=text_res.method,
                )
                db.add(run)
                db.commit()
                run_id = run.id

            with SessionFactory() as db:
                res = apply_decision_atomically(db, run_id, inv)

            if res.status.value != expected["expected_decision"]:
                decision_mismatches.append((file_name, res.status.value, expected["expected_decision"], res.reasons))

        print(f"\nField-level extraction accuracy: {matched_fields}/{total_fields} ({(matched_fields/total_fields)*100:.1f}%)")
        assert not decision_mismatches, f"Decision mismatches: {decision_mismatches}"
    finally:
        engine.dispose()
