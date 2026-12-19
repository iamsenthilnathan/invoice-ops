"""
Evaluate the UNMODIFIED extraction pipeline and decision engine against
backend/test_pdfs_diverse/ground_truth.json and print honest baseline metrics.
"""
import json
import sys
import tempfile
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


def main() -> None:
    pdf_dir = BACKEND_DIR / "test_pdfs_diverse"
    gt = json.loads((pdf_dir / "ground_truth.json").read_text(encoding="utf-8"))

    with tempfile.TemporaryDirectory() as td:
        eng = create_sqlite_engine(f"sqlite:///{td}/baseline.db")
        run_migrations(eng)
        SF = sessionmaker(bind=eng, future=True)
        with SF() as db:
            seed_database(db)

        total_f = 0
        matched_f = 0
        dec_ok = 0

        for fn in sorted(gt.keys()):
            exp = gt[fn]
            ing = ingest_pdf_from_path(pdf_dir / fn)
            tr = extract_text_from_pdf(ing.raw_bytes)
            inv = DeterministicInvoiceExtractor().extract(tr)

            misses = []
            for k in (
                "vendor_name",
                "invoice_number",
                "po_number",
                "currency",
                "subtotal",
                "tax_amount",
                "discount_amount",
                "total_amount",
            ):
                if k not in exp:
                    continue
                total_f += 1
                av = getattr(inv, k).value
                av_s = str(av) if av is not None else None
                ev = exp[k]
                if av_s is not None and ev is not None and k in ("subtotal", "tax_amount", "discount_amount", "total_amount"):
                    ok = Decimal(av_s) == Decimal(ev)
                else:
                    ok = av_s == ev
                if ok:
                    matched_f += 1
                else:
                    misses.append(f"{k}: got={av_s!r} exp={ev!r}")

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

            exp_dec = exp["expected_decision"]
            if res.status.value == exp_dec:
                dec_ok += 1
            print(f"{fn}: method={tr.method} decision={res.status.value} (exp={exp_dec}) misses={misses}")

        print(f"\nBASELINE field accuracy: {matched_f}/{total_f} ({matched_f / total_f * 100:.1f}%)")
        print(f"BASELINE decision match: {dec_ok}/{len(gt)}")
        eng.dispose()


if __name__ == "__main__":
    main()
