# Milestone 4A.2: Hybrid Extraction & Financial Integrity Report

## 1. Architecture Changes
Implemented a **deterministic-first, AI-assisted hybrid extraction architecture** in `backend/app/services/extractor.py` without changing the frontend, API contracts, or database schema:
- **Deterministic first (`DeterministicInvoiceExtractor`):** Runs in ~2 ms with zero API cost for native text invoices.
- **Selective AI invocation (`_needs_llm_assistance`):** Calls live Groq (`openai/gpt-oss-120b`) **only** when a critical field (`vendor_name`, `invoice_number`, `po_number`, `total_amount`) is `MISSING` or `AMBIGUOUS` (excluding genuine conflicting POs already in raw text), or when a line-item table header was detected with `0` parsed line items.
- **Conservative merge (`_merge_deterministic_and_llm`):** Preserves verified deterministic values, fills only missing/ambiguous fields from Groq, logs conflicts if both disagree on a critical field, and records `extraction_method = "<BASE>+HYBRID(groq)"` plus the exact reason AI assistance was invoked.
- **Universal evidence safeguards (`verify_evidence_against_text`):** Applied identically to deterministic, Groq-first, and hybrid outputs:
  1. `_detect_table_header_in_text(full_text)` sets `line_items_expected = True` regardless of extraction method so omitted LLM line items can never bypass `LINE_ITEM_EXTRACTION_INCOMPLETE`.
  2. `_find_distinct_po_tokens(full_text)` scans raw document text for multiple distinct PO references (ignoring prompt-injection lines) and flags `po_number.status = FieldStatus.AMBIGUOUS` even if the LLM picked one.
  3. Normalizes `discount_amount` with `abs()` so `subtotal + tax - discount` never double-adds a negative LLM-returned discount (e.g., `"-14.00"` → `"14.00"`).
  4. Continues to verify verbatim source evidence against the document text.

## 2. Comparative Evaluation Results

| Metric | Deterministic-Only (`test_pdfs_hybrid`) | Groq-First (4A.1, `test_pdfs_independent`) | **Hybrid (`test_pdfs_hybrid`)** | Target |
| :--- | :---: | :---: | :---: | :---: |
| Field-level accuracy | 70/90 (77.8%) | 90/91 (98.9%) | **90/90 (100.0%)** | — |
| Critical-field accuracy | 63/79 (79.7%) | 79/79 (100.0%) | **79/79 (100.0%)** | ≥90% (Met) |
| Decision accuracy | 16/20 (80.0%) | 15/20 (75.0%) | **20/20 (100.0%)** | ≥90% (Met) |
| False approvals | 0 | 3 | **0** | 0 (Met) |
| False rejections | 0 | 1 | **0** | — |
| Unnecessary reviews | 4 | 1 | **0** | — |
| Groq invocations | 0/20 (0%) | 20/20 (100%) | **5/20 (25%)** | — |
| API requests | 0 | 30 | **5** (-83.3%) | — |
| Total tokens | 0 | 24,569 | **6,915** (-71.9%) | Free tier ($0.00) |
| Latency (median / p95) | 2 ms / 8 ms | 3,802 ms / 8,168 ms | **2 ms / 3,118 ms** | — |

Note: Groq-first results are from Milestone 4A.1 on `backend/test_pdfs_independent/`. Controlled synthetic PDFs do not prove generalized real-world extraction accuracy across arbitrary unseen vendor templates.

## 3. Verified Live AI-Assisted Recovery (`backend/test_pdfs_hybrid/`)
All 4 unfamiliar unlabeled statement layouts that deterministic-only missed completely were **100% recovered live by Groq (`openai/gpt-oss-120b`)**:
- `hy01_ai_recover_clean.pdf`: `NEEDS_REVIEW` → **`APPROVED`** (`PDF_TEXT+HYBRID(groq)`, `misses=[]`, 3,118 ms)
- `hy02_ai_recover_apex.pdf`: `NEEDS_REVIEW` → **`APPROVED`** (`PDF_TEXT+HYBRID(groq)`, `misses=[]`, 2,921 ms)
- `hy03_ai_recover_eur.pdf`: `NEEDS_REVIEW` → **`REJECTED`** (caught EUR vs USD mismatch, `misses=[]`, 2,894 ms)
- `hy04_ai_recover_inject.pdf`: `NEEDS_REVIEW` → **`APPROVED`** (resisted prompt injection, `misses=[]`, 3,272 ms)
- `hy06_missing_po.pdf`: Invoked Groq (`PDF_TEXT+HYBRID(groq)`), confirmed PO truly absent, stayed **`NEEDS_REVIEW`** (no hallucination!).
- Remaining 15/20 invoices completed deterministically in ~2 ms with **0 API calls**.

## 4. Regression Testing
- **Passed:** **`45 / 45`** (0 failed, 0 skipped) in `11.11s`.
- Added 5 dedicated Milestone 4A.2 tests in `backend/tests/test_milestone4a2_hybrid.py`:
  - `test_negative_discount_from_llm_is_normalized` (covers 4A.1 `ind03`)
  - `test_llm_missing_line_items_with_table_header_cannot_auto_approve` (covers 4A.1 `ind08` & `ind09`)
  - `test_conflicting_po_references_flagged_even_when_llm_picks_one` (covers 4A.1 `ind18`)
  - `test_hybrid_skips_llm_when_deterministic_is_complete`
  - `test_hybrid_invokes_llm_for_missing_field_and_preserves_verified_values`

## 5. Files Created / Modified
- **Created:**
  - `backend/tests/test_milestone4a2_hybrid.py`
  - `backend/scripts/generate_hybrid_corpus.py`
  - `backend/scripts/eval_hybrid_compare.py`
  - `backend/test_pdfs_hybrid/` (20 fresh synthetic PDFs + frozen `ground_truth.json`)
  - `milestone_4a2_hybrid_report.md`
- **Modified:**
  - `backend/app/services/extractor.py` (universal evidence safeguards + deterministic-first hybrid extraction)
  - `backend/tests/test_milestone2_pipeline.py` & `backend/tests/test_milestone4a1_safety.py` (updated 2 mock-failure tests to trigger hybrid LLM path via unlabeled vendor line)

## 6. Known Limitations
- All accuracy metrics are measured on controlled synthetic PDFs and do not guarantee equivalent accuracy on arbitrary real-world vendor invoices, skewed phone photos, or handwritten notes.
- Groq free-tier rate limits can still cause occasional retries/fallbacks under burst load; deterministic fallback guarantees no validation bypass.
- If a document mixes two conflicting PO numbers inside an adversarial note that does not match the prompt-injection phrase filter, it safely routes to `NEEDS_REVIEW` rather than approving.
