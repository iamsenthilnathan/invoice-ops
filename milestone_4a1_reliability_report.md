# Milestone 4A.1: Groq Integration & Financial Safety Report

## 1. Live Groq Integration Status
- **Status:** **VERIFIED LIVE** (no API key printed or exposed anywhere).
- **Provider / Endpoint:** `groq` (`https://api.groq.com/openai/v1`)
- **Model:** `openai/gpt-oss-120b` — confirmed available via `GET /models` (`HTTP 200`, `requested_model_available: True`).
- **Environment auto-loading:** `python-dotenv` loads `backend/.env` automatically (`override=False`); `backend/.env` is verified excluded from Git via `.gitignore:2:.env`.
- **Single-invoice live smoke test (`ind01_clean.pdf`):**
  - `vendor_name`: `Acme Cloud Services Inc.` (`VERIFIED`)
  - `invoice_number`: `IND-2026-001` (`VERIFIED`)
  - `po_number`: `PO-2026-1001` (`VERIFIED`)
  - `total_amount`: `500.0` (`VERIFIED`)
  - `usage`: `1` request, `391` prompt tokens, `870` completion tokens, `1,261` total tokens.
- **Real rate-limit fallback verified:** On `ind15_vendor_mismatch.pdf`, Groq hit a free-tier failure/retry exhaustion and `extract_invoice_structured` seamlessly fell back to `PDF_TEXT+DETERMINISTIC_FALLBACK`, producing the exact right `REJECTED` decision.

## 2. Independent 20-Invoice Corpus Comparison (`backend/test_pdfs_independent/`)
Evaluated **without modifying the extractor against the independent corpus**.

| Metric | Deterministic (Config B) | Live Groq (`openai/gpt-oss-120b`) | Target |
| :--- | :---: | :---: | :---: |
| Field-level accuracy | **91/91 (100.0%)** | 90/91 (98.9%) | — |
| Critical-field accuracy | **79/79 (100.0%)** | **79/79 (100.0%)** | ≥90% (Met both) |
| Decision accuracy | **20/20 (100.0%)** | 15/20 (75.0%) | ≥90% (Deterministic met; Groq unmet) |
| False approvals | **0** | **3** (`ind08`, `ind09`, `ind18`) | 0 (Deterministic met; Groq unmet) |
| False rejections | **0** | 1 (`ind12`, cascading PO exhaustion) | — |
| Unnecessary reviews | **0** | 1 (`ind03`, discount sign `-14.00`) | — |
| Fallbacks used | N/A | 1/20 (`ind15`) | — |
| Latency (median / p95) | **12 ms / 3,319 ms** | 3,802 ms / 8,168 ms | — |
| API requests | 0 | 30 (includes retries) | — |
| Tokens (prompt / completion / total) | 0 | 7,694 / 16,875 / **24,569** | Free tier ($0.00) |

Note: Controlled synthetic PDFs do not prove generalized real-world extraction accuracy across unseen vendor templates.

## 3. Per-Invoice Live Groq Results (`backend/test_pdfs_independent/`)
| File | Method | Actual | Expected | Line Items | Latency | Misses |
| :--- | :--- | :--- | :--- | ---: | ---: | :--- |
| `ind01_clean.pdf` | PDF_TEXT+LLM(groq) | APPROVED | APPROVED | 0 | 1,839 ms | None |
| `ind02_tax_valid.pdf` | PDF_TEXT+LLM(groq) | APPROVED | APPROVED | 0 | 1,667 ms | None |
| `ind03_tax_discount_valid.pdf` | PDF_TEXT+LLM(groq) | **NEEDS_REVIEW** | APPROVED | 0 | 1,691 ms | `discount_amount: '-14.00'` |
| `ind04_missing_po.pdf` | PDF_TEXT+LLM(groq) | NEEDS_REVIEW | NEEDS_REVIEW | 1 | 3,033 ms | None |
| `ind05_duplicate_file.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 1 | 1,764 ms | None |
| `ind06_conflicting_dup.pdf` | PDF_TEXT+LLM(groq) | NEEDS_REVIEW | NEEDS_REVIEW | 0 | 1,595 ms | None |
| `ind07_currency_gbp.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 1 | 1,983 ms | None |
| `ind08_qty_over.pdf` | PDF_TEXT+LLM(groq) | **APPROVED** | NEEDS_REVIEW | 0 | 11,209 ms | None (missed line items!) |
| `ind09_price_diff.pdf` | PDF_TEXT+LLM(groq) | **APPROVED** | NEEDS_REVIEW | 0 | 1,646 ms | None (missed line items!) |
| `ind10_bad_math.pdf` | PDF_TEXT+LLM(groq) | NEEDS_REVIEW | NEEDS_REVIEW | 0 | 6,935 ms | None |
| `ind11_scan_clean.pdf` | OCR+LLM(groq) | APPROVED | APPROVED | 0 | 5,523 ms | None |
| `ind12_scan_rotated.pdf` | OCR+LLM(groq) | **REJECTED** | APPROVED | 0 | 4,572 ms | None (cascading PO exhaustion) |
| `ind13_closed_po.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 0 | 6,947 ms | None |
| `ind14_inactive_vendor.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 0 | 6,692 ms | None |
| `ind15_vendor_mismatch.pdf` | PDF_TEXT+DETERMINISTIC_FALLBACK | REJECTED | REJECTED | 0 | 7,155 ms | None (fallback worked!) |
| `ind16_zero_total.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 0 | 1,310 ms | None |
| `ind17_po_exhaust.pdf` | PDF_TEXT+LLM(groq) | REJECTED | REJECTED | 0 | 1,400 ms | None |
| `ind18_ambig_po.pdf` | PDF_TEXT+LLM(groq) | **APPROVED** | NEEDS_REVIEW | 0 | 4,950 ms | None (picked 1 of 2 POs!) |
| `ind19_prompt_inject.pdf` | PDF_TEXT+LLM(groq) | APPROVED | APPROVED | 0 | 6,625 ms | None |
| `ind20_bill_ref_clean.pdf` | PDF_TEXT+LLM(groq) | APPROVED | APPROVED | 1 | 8,168 ms | None |

## 4. Real Defects Exposed by Live Groq Evaluation (Why This Was Valuable)
1. **`line_items_expected` was only set on the deterministic path, not the LLM path (`ind08`, `ind09`):** Groq returned `line_items: []` on 16/20 invoices, so `decision_engine.py` skipped line-item matching and falsely approved `ind08_qty_over.pdf` ($750) and `ind09_price_diff.pdf` ($320).
2. **Cascading PO exhaustion (`ind12_scan_rotated.pdf`):** Because `ind08` and `ind09` were falsely approved, they consumed `$1,070` of `PO-2026-1002`'s `$1,500` balance, leaving only `$430`. After `ind11` (`$250`), only `$180` remained, causing valid `ind12` (`$250`) to be rejected!
3. **LLM silently picked one of two conflicting PO references (`ind18_ambig_po.pdf`):** Document listed both `PO-2026-1001` and `PO-2026-1002`; Groq emitted only `PO-2026-1001` instead of flagging ambiguity.
4. **Discount sign convention (`ind03_tax_discount_valid.pdf`):** Groq returned `discount_amount: "-14.00"` (signed negative). In `decision_engine.py`, `subtotal + tax - discount` turned `-(-14)` into `+14`, triggering an arithmetic mismatch review.

## 5. Financial Safety Fixes Completed in Milestone 4A.1
- Incomplete line-item guard (`LINE_ITEM_EXTRACTION_INCOMPLETE`) added in `decision_engine.py` (needs to also be populated by the LLM extraction path).
- Near-miss OCR vendor review lane (`h07_scan_noisy.pdf` now routes safely to `NEEDS_REVIEW` instead of hard `REJECTED`; distinct vendors remain `REJECTED`).
- Previous 20-invoice holdout corpus (`backend/test_pdfs_holdout/`) verified: **`0` false approvals, `0` false rejections**.

## 6. Files Created / Modified
- **Created:** `backend/.env.example`, `backend/.env` (gitignored), `backend/tests/test_milestone4a1_safety.py`, `backend/scripts/generate_independent_corpus.py`, `backend/scripts/eval_groq_independent.py`, `backend/test_pdfs_independent/`, `milestone_4a1_reliability_report.md`
- **Modified:** `backend/requirements.txt`, `backend/app/config.py`, `backend/app/schemas/invoice.py`, `backend/app/services/extractor.py`, `backend/app/services/decision_engine.py`

## 7. Recommended Hardening Before Enabling Live LLM by Default
1. Set `line_items_expected = True` in `LLMInvoiceExtractor` (or inside `verify_evidence_against_text`) whenever the source document contains a line-item table header (`Description` + `Qty`).
2. Cross-check **all** PO-pattern tokens in `full_text` inside `verify_evidence_against_text`; if ≥2 distinct PO numbers exist in the document text, mark `po_number.status = FieldStatus.AMBIGUOUS`.
3. Normalize `discount_amount` with `abs()` when parsing LLM output.
4. Keep `DeterministicInvoiceExtractor` as the primary path (or hybrid merge) for line items and ambiguity flags until LLM line-item recall reaches 100% on a **new** untouched evaluation set.

## 8. Regression Test Results
- **40/40 passed** (0 failed, 0 skipped).
