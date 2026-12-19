# Milestone 4A: Extraction Reliability & Decision Integrity Report

Git checkpoint before Milestone 4A: `13c47ed` (`Checkpoint before Milestone 4A: Milestone 3C complete`).

## 1. Architecture Changes & Reasoning
All improvements were made **strictly inside `backend/app/services/extractor.py`** without weakening any business rules in `decision_engine.py`, changing API contracts, or modifying the frontend:
- **Next-line value lookahead** (`_extract_amount_with_lookahead`): Pairs financial labels (`Subtotal:`, `Tax:`, `Discount:`, `Total Payable:`, `Balance Due:`) with values emitted on the immediately following line by right-aligned PDF generators (e.g., ReportLab `drawRightString`).
- **Alternative invoice terminology**: Supports `Invoice ID`, `Bill #`, `Ref`, `Order Ref`, `Total Payable`, `Balance Due`, `Balance Payable`, and `Issued:` while excluding `PO-` prefixes from invoice numbers and `Tax Invoice` from tax-amount parsing.
- **Multiple date formats**: Adds `DD Mon YYYY` and `Mon DD, YYYY` alongside ISO and numeric slash/dash dates.
- **Multi-line vertical table-cell parsing**: Supports styled corporate PDF tables where PyMuPDF emits `Description`, `Qty`, `Unit Price`, `Line Total` and each row cell on consecutive lines. Caught and resolved the `d05_qty_mismatch.pdf` false-approval bug discovered during evaluation.

## 2. Files Created or Modified
- **Created:**
  - `.gitignore` (protects `.env`, `*.db`, `backend/.venv`, `backend/uploads`, `frontend/node_modules`, `frontend/dist`)
  - `backend/scripts/generate_holdout_corpus.py` (frozen 20-invoice holdout corpus across 8 categories)
  - `backend/scripts/eval_holdout.py` (reusable evaluator reporting field/critical/decision accuracy, false approvals/rejections, unnecessary reviews, and median/p95 latency)
  - `backend/test_pdfs_holdout/` (20 frozen PDFs + `ground_truth.json`)
  - `milestone_4a_reliability_report.md`
- **Modified:**
  - `backend/app/services/extractor.py` (general deterministic extraction improvements; zero vendor-specific hardcoding)

## 3. Live LLM Integration Status (Configuration C)
- **Status:** `NOT_CONFIGURED` — No `LLM_PROVIDER`, `LLM_API_KEY`, `OPENAI_API_KEY`, or `GEMINI_API_KEY` environment variables are present on this machine.
- Per instructions, **no live LLM call was simulated**. The existing `LLMInvoiceExtractor` (`openai` / `gemini` via `httpx` with `<untrusted_invoice_document>` prompt-injection delimiters) remains intact and falls back cleanly to `DeterministicInvoiceExtractor`.
- **To enable Configuration C (PowerShell):**
  ```powershell
  $env:LLM_PROVIDER = "gemini"   # or "openai"
  $env:LLM_API_KEY  = "<your-api-key>"
  # Optional:
  $env:LLM_MODEL    = "gemini-2.0-flash"  # or "gpt-4o-mini"
  ```

## 4. Baseline vs. Improved Evaluation Table

### Frozen 20-Invoice Holdout Corpus (`backend/test_pdfs_holdout/`)
| Metric | Config A (Baseline) | Config B (Improved) | Config C (Live LLM) | Target |
| :--- | :---: | :---: | :---: | :---: |
| Field-level accuracy | 67/101 (66.3%) | **100/101 (99.0%)** | Not run (no API key) | — |
| Critical-field accuracy | 49/78 (62.8%) | **77/78 (98.7%)** | Not run (no API key) | ≥90% (Met) |
| Decision accuracy | 12/20 (60.0%) | **19/20 (95.0%)** | Not run (no API key) | ≥90% (Met) |
| False approvals | 0 | **0** | Not run | 0 (Met) |
| False rejections | 1 | 1 (`h07_scan_noisy.pdf`) | Not run | — |
| Unnecessary human reviews | 7 | **0** | Not run | — |
| Extraction failures | 0 | 0 | Not run | — |
| Latency (median / p95) | 16 ms / 3,695 ms | **25 ms / 3,898 ms** | Not run | — |

### Separate 8-Invoice Diverse Corpus (`backend/test_pdfs_diverse/`)
| Metric | Config A (Original) | Config B (w/ Lookahead) | Config B (w/ Vertical Table Fix) |
| :--- | :---: | :---: | :---: |
| Field-level accuracy | 25/38 (65.8%) | 37/38 (97.4%) | **37/38 (97.4%)** |
| Critical-field accuracy | — | 31/32 (96.9%) | **31/32 (96.9%)** |
| Decision accuracy | 5/8 (62.5%) | 7/8 (87.5%) | **8/8 (100.0%)** |
| False approvals | 0 | **1** (`d05_qty_mismatch.pdf`) | **0** |
| False rejections | 0 | 0 | **0** |
| Unnecessary reviews | 3 | 0 | **0** |
| Latency (median / p95) | — | 12 ms / 29 ms | **11 ms / 32 ms** |

Note: These metrics reflect controlled synthetic PDF corpora and must **not** be generalized to arbitrary real-world vendor invoices.

## 5. Per-Invoice Results — Frozen 20-Invoice Holdout (Config B)
| File | Method | Actual | Expected | Latency | Misses |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `h01_unfamiliar_clean.pdf` | PDF_TEXT | APPROVED | APPROVED | 33 ms | None |
| `h02_unfamiliar_date_format.pdf` | PDF_TEXT | APPROVED | APPROVED | 12 ms | None |
| `h03_unfamiliar_multi_item.pdf` | PDF_TEXT | APPROVED | APPROVED | 10 ms | None |
| `h04_unfamiliar_eur_mismatch.pdf` | PDF_TEXT | REJECTED | REJECTED | 11 ms | None |
| `h05_scan_clean.pdf` | OCR | APPROVED | APPROVED | 5,068 ms | None |
| `h06_scan_tilted.pdf` | OCR | APPROVED | APPROVED | 3,564 ms | None |
| `h07_scan_noisy.pdf` | OCR | **REJECTED** | APPROVED | 3,898 ms | `vendor_name: 'Acme CloudServicesInc.'` |
| `h08_multipage_digital.pdf` | PDF_TEXT | APPROVED | APPROVED | 30 ms | None |
| `h09_multipage_mixed.pdf` | MIXED | APPROVED | APPROVED | 2,915 ms | None |
| `h10_multicol_summary.pdf` | PDF_TEXT | APPROVED | APPROVED | 25 ms | None |
| `h11_missing_po.pdf` | PDF_TEXT | NEEDS_REVIEW | NEEDS_REVIEW | 19 ms | None |
| `h12_ambiguous_po.pdf` | PDF_TEXT | NEEDS_REVIEW | NEEDS_REVIEW | 19 ms | None |
| `h13_duplicate_renamed.pdf` | PDF_TEXT | REJECTED | REJECTED | 21 ms | None |
| `h14_conflicting_duplicate.pdf` | PDF_TEXT | NEEDS_REVIEW | NEEDS_REVIEW | 21 ms | None |
| `h15_tax_discount_valid.pdf` | PDF_TEXT | APPROVED | APPROVED | 23 ms | None |
| `h16_arithmetic_mismatch.pdf` | PDF_TEXT | NEEDS_REVIEW | NEEDS_REVIEW | 49 ms | None |
| `h17_po_balance_ok.pdf` | PDF_TEXT | APPROVED | APPROVED | 105 ms | None |
| `h18_po_balance_exceeded.pdf` | PDF_TEXT | REJECTED | REJECTED | 61 ms | None |
| `h19_adversarial_injection.pdf` | PDF_TEXT | APPROVED | APPROVED | 22 ms | None |
| `h20_adversarial_conflicting_total.pdf` | PDF_TEXT | NEEDS_REVIEW | NEEDS_REVIEW | 25 ms | None |

## 6. Remaining Extraction Failures & Root Causes
1. **`h07_scan_noisy.pdf` (holdout):** RapidOCR dropped internal whitespace in a blurred/noisy scan, extracting `'Acme CloudServicesInc.'` instead of `'Acme Cloud Services Inc.'`. Because we intentionally did **not** weaken vendor-matching rules in `decision_engine.py`, it was safely rejected rather than falsely matched.
2. **`d08_unfamiliar_layout.pdf` (diverse corpus):** Header has no explicit `Vendor:` / `From:` prefix (`NORTHSTAR DATA LABS`), so `vendor_name` stayed `None` and routed safely to `NEEDS_REVIEW`.

## 7. Financial Integrity & Regression Tests
- **Backend regression suite:** `35 passed, 0 failed, 0 skipped` in `21.59s`.
- All existing financial integrity guarantees remain intact (duplicate file hash rejection, concurrent PO contention, concurrent identical uploads, currency mismatch, zero/negative totals, +1 cent over PO balance, line-item quantity mismatch, evidence grounding, mocked LLM outage fallback, path-traversal blocking, and midway rollback).
- **Line-item safety catch:** During Milestone 4A evaluation, `d05_qty_mismatch.pdf` initially slipped through as a false approval because styled vertical PDF table cells yielded `line_items=[]`. Adding vertical 4-line table parsing resolved it cleanly (**39 total PDFs evaluated across regression + diverse + holdout: 0 false approvals**).

## 8. Known Limitations
- Configuration C (Live LLM) could not be benchmarked without an API key (`LLM_PROVIDER` / `LLM_API_KEY`).
- Controlled synthetic PDFs do not prove generalized real-world extraction accuracy across unseen vendor templates.
- Noisy/blurred scans can drop spaces between words in OCR output (`h07_scan_noisy.pdf`).

## 9. Recommendations for Milestone 4B
1. **Treat missing `line_items` conservatively:** When a PO has line items and the invoice PDF contains a detected table header (`Description` / `Qty`) yet `line_items` parsed to empty, route to `NEEDS_REVIEW` rather than skipping line-item validation silently.
2. **Near-miss OCR vendor review lane:** Route whitespace-insensitive vendor matches against the matched PO's vendor to `NEEDS_REVIEW` instead of hard `REJECTED` so noisy scans (`h07`) don't trigger false rejections while still requiring human confirmation.
3. **Evaluate Configuration C (Live LLM):** Once an API key is configured, run `eval_holdout.py` with `LLM_PROVIDER` enabled to benchmark live LLM accuracy, cost, and latency against Config B.
4. **Milestone 4B UX polish:** In `ExecutionHistoryView.tsx`, collapse paired `STARTED`/`COMPLETED` event rows into one row per stage and map the legacy `VALIDATION` event label.
