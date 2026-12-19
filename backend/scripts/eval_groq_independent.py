"""
Evaluate LIVE Groq-assisted extraction against the frozen 20-invoice independent
corpus (backend/test_pdfs_independent/) WITHOUT modifying the extractor.
Never prints or logs API credentials.
"""
import json
import statistics
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.config  # noqa: F401 - loads backend/.env
from sqlalchemy.orm import sessionmaker

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun
from app.db.seed import seed_database
from app.services.extractor import LLMInvoiceExtractor, extract_invoice_structured
from app.services.pdf_ingestion import ingest_pdf_from_path
from app.services.run_service import apply_decision_atomically
from app.services.text_extractor import extract_text_from_pdf


CRITICAL_KEYS = ("vendor_name", "invoice_number", "po_number", "total_amount")
ALL_KEYS = ("vendor_name", "invoice_number", "po_number", "currency", "subtotal", "tax_amount", "discount_amount", "total_amount")
DECIMAL_KEYS = ("subtotal", "tax_amount", "discount_amount", "total_amount")


def main() -> None:
    pdf_dir = BACKEND_DIR / "test_pdfs_independent"
    gt = json.loads((pdf_dir / "ground_truth.json").read_text(encoding="utf-8"))

    llm = LLMInvoiceExtractor(max_retries=2, timeout_seconds=30.0)
    if not llm.is_configured:
        raise SystemExit("Groq is not configured in backend/.env")

    total_f = matched_f = 0
    crit_total = crit_matched = 0
    dec_ok = false_approvals = false_rejections = unnecessary_reviews = 0
    fallback_count = 0
    durations_ms = []
    rows = []

    with tempfile.TemporaryDirectory() as td:
        eng = create_sqlite_engine(f"sqlite:///{td}/groq_eval.db")
        run_migrations(eng)
        SF = sessionmaker(bind=eng, future=True)
        with SF() as db:
            seed_database(db)

        for idx, fn in enumerate(sorted(gt.keys())):
            if idx > 0:
                time.sleep(1.5)  # polite pacing for Groq free-tier TPM/RPM limits
            exp = gt[fn]
            t0 = time.perf_counter()
            ing = ingest_pdf_from_path(pdf_dir / fn)
            tr = extract_text_from_pdf(ing.raw_bytes)
            inv = extract_invoice_structured(tr, llm_extractor=llm)
            dur = int((time.perf_counter() - t0) * 1000)
            durations_ms.append(dur)

            if inv.extraction_method and "DETERMINISTIC_FALLBACK" in inv.extraction_method:
                fallback_count += 1

            with SF() as db:
                r = InvoiceRun(
                    file_name=ing.file_name,
                    file_hash=ing.file_hash,
                    status="PROCESSING",
                    extraction_method=inv.extraction_method or tr.method,
                )
                db.add(r)
                db.commit()
                rid = r.id

            with SF() as db:
                res = apply_decision_atomically(db, rid, inv)

            misses = []
            for k in ALL_KEYS:
                if k not in exp:
                    continue
                total_f += 1
                is_crit = k in CRITICAL_KEYS
                if is_crit:
                    crit_total += 1
                av = getattr(inv, k).value
                av_s = str(av) if av is not None else None
                ev = exp[k]
                if av_s is not None and ev is not None and k in DECIMAL_KEYS:
                    ok = Decimal(av_s) == Decimal(ev)
                else:
                    ok = av_s == ev
                if ok:
                    matched_f += 1
                    if is_crit:
                        crit_matched += 1
                else:
                    misses.append(f"{k}: got={av_s!r} exp={ev!r}")

            actual_dec = res.status.value
            exp_dec = exp["expected_decision"]
            if actual_dec == exp_dec:
                dec_ok += 1
            elif actual_dec == "APPROVED":
                false_approvals += 1
            elif actual_dec == "REJECTED":
                false_rejections += 1
            elif actual_dec == "NEEDS_REVIEW":
                unnecessary_reviews += 1

            rows.append((fn, inv.extraction_method, actual_dec, exp_dec, len(inv.line_items), dur, misses))
            print(f"  [{'OK' if actual_dec == exp_dec else 'DIFF'}] {fn}: method={inv.extraction_method} actual={actual_dec} exp={exp_dec} items={len(inv.line_items)} ({dur}ms) misses={misses}", flush=True)

        eng.dispose()

    sorted_d = sorted(durations_ms)
    p95 = sorted_d[max(0, int(len(sorted_d) * 0.95) - 1)]
    med = int(statistics.median(sorted_d))

    print("\n=== LIVE GROQ SUMMARY (test_pdfs_independent) ===")
    print(f"Model:             {llm.model} ({llm.provider})")
    print(f"Field accuracy:    {matched_f}/{total_f} ({matched_f/total_f*100:.1f}%)")
    print(f"Critical accuracy: {crit_matched}/{crit_total} ({crit_matched/crit_total*100:.1f}%)")
    print(f"Decision accuracy: {dec_ok}/{len(gt)} ({dec_ok/len(gt)*100:.1f}%)")
    print(f"False approvals:   {false_approvals}")
    print(f"False rejections:  {false_rejections}")
    print(f"Unnecessary rev:   {unnecessary_reviews}")
    print(f"Fallbacks used:    {fallback_count}/{len(gt)}")
    print(f"Latency med/p95:   {med} ms / {p95} ms")
    print(f"Usage:             {llm.last_usage}")


if __name__ == "__main__":
    main()
