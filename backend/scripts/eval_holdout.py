"""
Evaluate the extraction & decision pipeline against a corpus folder with ground_truth.json.
Prints full accuracy metrics, false approvals, false rejections, unnecessary reviews,
latency (median & p95), and per-invoice results.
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

from sqlalchemy.orm import sessionmaker

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import InvoiceRun
from app.db.seed import seed_database
from app.services.extractor import DeterministicInvoiceExtractor
from app.services.pdf_ingestion import ingest_pdf_from_path
from app.services.run_service import apply_decision_atomically
from app.services.text_extractor import extract_text_from_pdf


CRITICAL_KEYS = ("vendor_name", "invoice_number", "po_number", "total_amount")
ALL_KEYS = ("vendor_name", "invoice_number", "po_number", "currency", "subtotal", "tax_amount", "discount_amount", "total_amount")
DECIMAL_KEYS = ("subtotal", "tax_amount", "discount_amount", "total_amount")


def eval_corpus(corpus_name: str = "test_pdfs_holdout") -> dict:
    pdf_dir = BACKEND_DIR / corpus_name
    gt = json.loads((pdf_dir / "ground_truth.json").read_text(encoding="utf-8"))

    total_f = matched_f = 0
    crit_total = crit_matched = 0
    dec_ok = false_approvals = false_rejections = unnecessary_reviews = 0
    durations_ms = []
    rows = []

    with tempfile.TemporaryDirectory() as td:
        eng = create_sqlite_engine(f"sqlite:///{td}/eval.db")
        run_migrations(eng)
        SF = sessionmaker(bind=eng, future=True)
        with SF() as db:
            seed_database(db)

        for fn in sorted(gt.keys()):
            exp = gt[fn]
            t0 = time.perf_counter()
            ing = ingest_pdf_from_path(pdf_dir / fn)
            tr = extract_text_from_pdf(ing.raw_bytes)
            inv = DeterministicInvoiceExtractor().extract(tr)

            with SF() as db:
                r = InvoiceRun(
                    file_name=ing.file_name,
                    file_hash=ing.file_hash,
                    status="PROCESSING",
                    extraction_method=tr.method,
                )
                db.add(r)
                db.commit()
                rid = r.id

            with SF() as db:
                res = apply_decision_atomically(db, rid, inv)
            dur = int((time.perf_counter() - t0) * 1000)
            durations_ms.append(dur)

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
            else:
                if actual_dec == "APPROVED":
                    false_approvals += 1
                elif actual_dec == "REJECTED":
                    false_rejections += 1
                elif actual_dec == "NEEDS_REVIEW":
                    unnecessary_reviews += 1

            rows.append((fn, tr.method, actual_dec, exp_dec, dur, misses))
        eng.dispose()

    sorted_d = sorted(durations_ms)
    p95 = sorted_d[max(0, int(len(sorted_d) * 0.95) - 1)]
    med = int(statistics.median(sorted_d))

    print(f"=== {corpus_name} ===")
    for fn, method, act, exp_d, dur, misses in rows:
        flag = "OK" if act == exp_d else "DIFF"
        print(f"  [{flag}] {fn}: method={method} actual={act} exp={exp_d} ({dur}ms) misses={misses}")

    print(f"\nField accuracy:    {matched_f}/{total_f} ({matched_f/total_f*100:.1f}%)")
    print(f"Critical accuracy: {crit_matched}/{crit_total} ({crit_matched/crit_total*100:.1f}%)")
    print(f"Decision accuracy: {dec_ok}/{len(gt)} ({dec_ok/len(gt)*100:.1f}%)")
    print(f"False approvals:   {false_approvals}")
    print(f"False rejections:  {false_rejections}")
    print(f"Unnecessary rev:   {unnecessary_reviews}")
    print(f"Latency med/p95:   {med} ms / {p95} ms")
    return {
        "field": f"{matched_f}/{total_f}",
        "critical": f"{crit_matched}/{crit_total}",
        "decision": f"{dec_ok}/{len(gt)}",
        "false_approvals": false_approvals,
        "false_rejections": false_rejections,
        "unnecessary_reviews": unnecessary_reviews,
        "median_ms": med,
        "p95_ms": p95,
    }


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "test_pdfs_holdout"
    eval_corpus(target)
