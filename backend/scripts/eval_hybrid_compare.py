"""
Compare Deterministic-only vs Hybrid (Deterministic-first + live Groq) on
backend/test_pdfs_hybrid/ using equivalent fresh SQLite database states.
Never prints API keys.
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

import app.config  # noqa: F401
from sqlalchemy.orm import sessionmaker

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun
from app.db.seed import seed_database
from app.services.extractor import (
    DeterministicInvoiceExtractor,
    LLMInvoiceExtractor,
    extract_invoice_hybrid,
)
from app.services.pdf_ingestion import ingest_pdf_from_path
from app.services.run_service import apply_decision_atomically
from app.services.text_extractor import extract_text_from_pdf


CRITICAL_KEYS = ("vendor_name", "invoice_number", "po_number", "total_amount")
ALL_KEYS = ("vendor_name", "invoice_number", "po_number", "currency", "subtotal", "tax_amount", "discount_amount", "total_amount")
DECIMAL_KEYS = ("subtotal", "tax_amount", "discount_amount", "total_amount")


def run_mode(mode: str, gt: dict, pdf_dir: Path) -> dict:
    llm = LLMInvoiceExtractor(max_retries=2, timeout_seconds=30.0) if mode == "hybrid" else None
    total_f = matched_f = crit_total = crit_matched = 0
    dec_ok = false_approvals = false_rejections = unnecessary_reviews = llm_invocations = 0
    durations_ms = []

    with tempfile.TemporaryDirectory() as td:
        eng = create_sqlite_engine(f"sqlite:///{td}/{mode}.db")
        run_migrations(eng)
        SF = sessionmaker(bind=eng, future=True)
        with SF() as db:
            seed_database(db)

        for fn in sorted(gt.keys()):
            exp = gt[fn]
            t0 = time.perf_counter()
            ing = ingest_pdf_from_path(pdf_dir / fn)
            tr = extract_text_from_pdf(ing.raw_bytes)
            if mode == "deterministic":
                inv = DeterministicInvoiceExtractor().extract(tr)
            else:
                inv = extract_invoice_hybrid(tr, llm_extractor=llm)
                if inv.extraction_method and "HYBRID(" in inv.extraction_method:
                    llm_invocations += 1
                    time.sleep(1.2)  # polite pacing for free-tier limits
            dur = int((time.perf_counter() - t0) * 1000)
            durations_ms.append(dur)

            with SF() as db:
                r = InvoiceRun(file_name=ing.file_name, file_hash=ing.file_hash, status="PROCESSING", extraction_method=inv.extraction_method or tr.method)
                db.add(r); db.commit(); rid = r.id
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
                ok = (Decimal(av_s) == Decimal(ev)) if (av_s and ev and k in DECIMAL_KEYS) else (av_s == ev)
                if ok:
                    matched_f += 1
                    if is_crit:
                        crit_matched += 1
                else:
                    misses.append(f"{k}: got={av_s!r} exp={ev!r}")

            act = res.status.value
            ed = exp["expected_decision"]
            if act == ed:
                dec_ok += 1
            elif act == "APPROVED":
                false_approvals += 1
            elif act == "REJECTED":
                false_rejections += 1
            elif act == "NEEDS_REVIEW":
                unnecessary_reviews += 1

            print(f"  [{mode}] {'OK' if act == ed else 'DIFF'} {fn}: method={inv.extraction_method} actual={act} exp={ed} ({dur}ms) misses={misses}", flush=True)
        eng.dispose()

    s = sorted(durations_ms)
    return {
        "mode": mode,
        "field": f"{matched_f}/{total_f} ({matched_f/total_f*100:.1f}%)",
        "critical": f"{crit_matched}/{crit_total} ({crit_matched/crit_total*100:.1f}%)",
        "decision": f"{dec_ok}/{len(gt)} ({dec_ok/len(gt)*100:.1f}%)",
        "false_approvals": false_approvals,
        "false_rejections": false_rejections,
        "unnecessary_reviews": unnecessary_reviews,
        "llm_invocations": llm_invocations,
        "median_ms": int(statistics.median(s)),
        "p95_ms": s[max(0, int(len(s) * 0.95) - 1)],
        "usage": llm.last_usage if llm else {"requests": 0, "total_tokens": 0},
    }


def main():
    pdf_dir = BACKEND_DIR / "test_pdfs_hybrid"
    gt = json.loads((pdf_dir / "ground_truth.json").read_text(encoding="utf-8"))
    print("=== MODE 1: DETERMINISTIC-ONLY ===")
    d_res = run_mode("deterministic", gt, pdf_dir)
    print("\n=== MODE 2: HYBRID (DETERMINISTIC-FIRST + LIVE GROQ) ===")
    h_res = run_mode("hybrid", gt, pdf_dir)
    print("\n=== SUMMARY ===")
    print(json.dumps({"deterministic": d_res, "hybrid": h_res}, indent=2))


if __name__ == "__main__":
    main()
