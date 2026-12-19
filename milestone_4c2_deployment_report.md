# Milestone 4C.2: Final Live Verification & Deployment Report

**Date:** 2026-12-19  
**Public Application URL:** **https://invoice-ops-demo.onrender.com/**  
**GitHub Repository:** https://github.com/iamsenthilnathan/invoice-ops (`master` @ `3224205`)  
**Release Status:** **Deployed & Verified Live** (stop before video recording / application submission)

---

## 1. Deployment Fixes Applied During Live Verification

Testing directly against Render surfaced **three real container/demo defects** that were fixed, committed, pushed, and re-verified live:

1. **`118a1b9` — Deploy hardening:**
   - Bound `uvicorn` to `${PORT:-8000}` in `Dockerfile` for Render's injected port.
   - Added SPA deep-link fallback route in `backend/app/main.py` so refreshing `/overview`, `/purchase-orders`, and `/runs/1` returns `200 text/html` instead of `404`.
   - Added `PUBLIC_DEMO_MODE=true` SHA-256 allowlist restricting `/api/invoices/upload` to the 6 supplied synthetic sample PDFs (HTTP `403` for arbitrary external uploads, protecting visitor document privacy).
2. **`4fe4b1d` — Live deploy defects:**
   - Fixed `demo_04_exceeds_po_balance.pdf` (was `$8,000.00`, which fit inside `PO-2026-1001`'s `$8,400.00` remaining balance after `demo_01`). Regenerated as two valid PO line items totaling **`$9,000.00`** so it cleanly triggers **`REJECTED` (Insufficient PO remaining balance)**.
   - Added OpenCV/X11 runtime libraries (`libgl1`, `libxcb1`, `libsm6`, `libxext6`, `libxrender1`) to `Dockerfile`.
3. **`3224205` — OCR on Render Free Tier (`512 MB RAM` / `0.1 CPU`):**
   - `rapidocr-onnxruntime` OOM-killed the 512 MB Render worker (`HTTP 502 Bad Gateway`, leaving `demo_05` stuck at `PROCESSING`).
   - Switched container OCR in `backend/app/services/text_extractor.py`, `Dockerfile`, and `render.yaml` to subprocess-isolated, grayscale **`tesseract-ocr`** (`OCR_ENGINE=tesseract`, `OCR_DPI=150`, bounded `25s` timeout), retaining `RapidOCR` as local fallback. Result: **zero 502s, zero OOMs, `failed_count: 0`**.

---

## 2. Live End-to-End Verification Results (`https://invoice-ops-demo.onrender.com/`)

Verified directly against a clean seeded database (`0` runs) on commit `3224205`:

| Run | Sample Invoice | Status | Extraction Method | Duration | PO & Balance (`before → after`) | Verified Outcome |
| --- | --- | --- | --- | ---: | --- | --- |
| `#1` | `demo_01_clean_approved.pdf` | **`APPROVED`** | `PDF_TEXT+DETERMINISTIC_FALLBACK` | `594 ms` | `PO-2026-1001`: `$10,000.00 → $8,400.00` | All validation rules passed (`$1,600.00`). |
| `#2` | `demo_02_quantity_discrepancy.pdf` | **`NEEDS_REVIEW`** | `PDF_TEXT+DETERMINISTIC_FALLBACK` | `208 ms` | `PO-2026-1002`: `$1,500.00 → $1,500.00` | Quantity `4` exceeds PO quantity `2` (`Standing Desk Converters`). |
| `#3` | `demo_03_duplicate.pdf` | **`REJECTED`** | `PDF_TEXT+DETERMINISTIC_FALLBACK` | `204 ms` | `PO-2026-1001`: `$8,400.00 → $8,400.00` | Exact file already processed in run `#1`. |
| `#4` | `demo_04_exceeds_po_balance.pdf` | **`REJECTED`** | `PDF_TEXT+DETERMINISTIC_FALLBACK` | `352 ms` | `PO-2026-1001`: `$8,400.00 → $8,400.00` | Invoice `$9,000.00` exceeds remaining balance `$8,400.00`. |
| `#5` | `demo_05_scanned_ocr.pdf` | **`APPROVED`** | `OCR+DETERMINISTIC_FALLBACK` | `12,910 ms` | `PO-2026-1002`: `$1,500.00 → $1,250.00` | Tesseract OCR stage: `12,699 ms` (no 502/OOM). |
| `#6` | `demo_06_unfamiliar_ai_assisted.pdf` | **`APPROVED`** | **`PDF_TEXT+HYBRID(groq)`** | `1,813 ms` | `PO-2026-1001`: `$8,400.00 → $8,100.00` | Live Groq recovery of unlabeled statement (`$300.00`). |

### Scanned Invoice (`demo_05_scanned_ocr.pdf`) Field-Level OCR Accuracy vs. Ground Truth

| Field | Expected Ground Truth | Live Tesseract Extracted | Status | Match |
| --- | --- | --- | --- | --- |
| `vendor_name` | `Apex Office Supplies LLC` | `Apex Office Supplies LLC` | `VERIFIED` (p.1) | **EXACT** |
| `invoice_number` | `DEMO-SCAN-005` | `DEMO-SCAN-005` | `VERIFIED` (p.1) | **EXACT** |
| `invoice_date` | `2026-12-19` | `2026-12-19` | `VERIFIED` (p.1) | **EXACT** |
| `po_number` | `PO-2026-1002` | `PO-2026-1002` | `VERIFIED` (p.1) | **EXACT** |
| `currency` | `USD` | `USD` | `VERIFIED` (p.1) | **EXACT** |
| `subtotal` | `250.00` | `250.00` | `VERIFIED` (p.1) | **EXACT** |
| `tax_amount` | `0.00` | `0.00` | `VERIFIED` (p.1) | **EXACT** |
| `total_amount` | `250.00` | `250.00` | `VERIFIED` (p.1) | **EXACT** |
| `line_items` | `1` item (`Standing Desk Converters`, qty `1`, `$250.00`) | `[]` | Not extracted | **Miss** *(no table header row in `demo_05`)* |

- **Production OCR isolation:** With `OCR_ENGINE=tesseract` in `Dockerfile` and `render.yaml`, `RapidOCR` is **never** imported or loaded in production. Verified by unit tests (`test_tesseract_mode_never_loads_rapidocr` and `test_ocr_timeout_fails_safely_without_approval`).

### Final Live PO Balances & Dashboard Summary
- `PO-2026-1001`: `$10,000.00` total | `$1,900.00` invoiced | **`$8,100.00` remaining** (`PARTIALLY_INVOICED`)
- `PO-2026-1002`: `$2,500.00` total | `$1,250.00` invoiced | **`$1,250.00` remaining** (`PARTIALLY_INVOICED`)
- `PO-2026-1003`: `$5,000.00` total | `$5,000.00` invoiced | `$0.00` remaining (`CLOSED`)
- `PO-2026-1004`: `$1,500.00` total | `$0.00` invoiced | `$1,500.00` remaining (`OPEN`)
- **Dashboard Summary (after 8 runs including repeat-session test):** `total: 8`, `approved: 3`, `rejected: 4`, `needs_review: 1`, `failed: 0`, `approved_value_by_currency: {"USD": 215000}`, `median_duration_ms: 473`, `auto_decision_rate: 0.875`.

---

## 3. Second-Evaluator Repeatability Check

Re-submitting `demo_01_clean_approved.pdf` and `demo_06_unfamiliar_ai_assisted.pdf` in a second session against the live shared DB:
- **Run `#7` (`demo_01_clean_approved.pdf`):** **`REJECTED`** — `Exact file already processed in run #1.` (PO balance unchanged at `$8,100.00`).
- **Run `#8` (`demo_06_unfamiliar_ai_assisted.pdf`):** **`REJECTED`** — `Exact file already processed in run #6.` (PO balance unchanged at `$8,100.00`).

**Known limitation:** Because the public demo intentionally uses a single shared ephemeral SQLite database with strict duplicate prevention (and no unrestricted public reset endpoint), subsequent evaluators who re-upload an already-processed sample PDF will see duplicate rejection rather than initial approval. Evaluators can either inspect the existing Runs `#1–#6` directly in the **Decision inbox** or run after a container idle restart/redeploy resets `/tmp` to the clean seeded state.

---

## 4. Security, Quota & Regression Verification

| Check | Result |
| --- | --- |
| Live `/api/health` | `200 OK` (`1,467 ms` warm), `database: connected`, `llm_provider_configured: true` |
| `x-content-type-options: nosniff` | Present on API, HTML, JS, and PDF responses |
| `PUBLIC_DEMO_MODE=true` block | Non-sample PDF upload returned HTTP **`403 Forbidden`** with actionable message |
| Secret scan (Git + live JS bundle) | **`0` matches** (`gsk_`, `sk-`, `AIza`, `LLM_API_KEY`) |
| Groq free-tier quota verified live | `100` req/day, `8,000` tokens/min; server-wide cap `LLM_DAILY_CALL_LIMIT=100` with deterministic fallback |
| Per-IP upload rate limit | `UPLOAD_RATE_LIMIT_PER_MIN=10` |
| SPA deep links (`/overview`, `/purchase-orders`, `/runs/1`) | All return `200 text/html` |
| Backend regression suite (`pytest`) | **`48 passed, 0 failed, 0 skipped`** in `12.50s` (includes 2 new Tesseract isolation & timeout safety tests; 2 minor Starlette deprecation warnings) |

---

## 5. Live Browser, PDF.js & `axe-core` Accessibility Audit

Executed directly against **`https://invoice-ops-demo.onrender.com/`** via headless Chrome + CDP:
- **Console errors:** `0`
- **Page exceptions:** `0`
- **Network errors:** `1` (`net::ERR_ABORTED` from normal Fetch cancellation on rapid PDF switch)
- **PDF.js canvas rendering:** Verified live (`338×437` canvas on inbox default, `demo_01`, `demo_05`, and `demo_06`). Note: `demo_05_scanned_ocr.pdf` is `10.4 MB` uncompressed image PDF, so its viewer takes a few extra seconds over Render Free tier bandwidth.
- **`axe-core` 4.10.2 (Decision inbox):** **`38` rules passed**, `2` incomplete, **`2` violation types**:
  - `aria-required-attr` (`critical`, `1` node) — missing required ARIA attribute.
  - `color-contrast` (`serious`, `10` nodes) — secondary/muted text contrast tuning needed.
- **Screenshots captured from live Render deployment:** `screenshots/live/` (`live_01_inbox_review_1440.png` through `live_12_inbox_1280.png`).

---

## 6. Known Limitations (Honest Disclosure)

1. **Shared ephemeral DB:** Resets to clean seeded state on Render restarts/redeploys; no per-visitor isolation (mitigated via `PUBLIC_DEMO_MODE=true` SHA-256 allowlist).
2. **Cold starts:** Render Free tier spins down after ~15 min idle (~30–60s first wake-up).
3. **`demo_05_scanned_ocr.pdf` size & line items:** File is `10.4 MB` uncompressed PNG-in-PDF (slow first load in browser PDF viewer), and omits a table header row so `line_items: []` even though all 8 header/financial fields are `VERIFIED`.
4. **Remaining `axe-core` items:** `1` critical `aria-required-attr` and `10` serious `color-contrast` nodes identified on the live inbox (non-blocking for functional demo; clearly disclosed rather than claiming full WCAG AA compliance).
5. **Scope:** Read-only review workflow, PO-only matching (no goods receipt verification), no actual payment execution.

---

## 7. Five-Minute Submission Video Script (Exact Sequence)

| Time | Screen / Action | Sample Invoice | Narration Key Points |
| --- | --- | --- | --- |
| **0:00–0:30** | Open **https://invoice-ops-demo.onrender.com/** (Decision inbox) | — | "This is Invoice Ops — an explainable Accounts Payable decision workspace built for Zamp's case study. Notice we open straight into exceptions, not decorative charts." |
| **0:30–1:15** | Click **Upload invoice** → show 6 synthetic samples + demo-only warning → upload `demo_01_clean_approved.pdf` | `demo_01_clean_approved.pdf` | Explain `PUBLIC_DEMO_MODE` safety, live persisted processing stages, **`APPROVED`**, `$1,600.00`, `PO-2026-1001` moving from `$10,000.00` to `$8,400.00`. Emphasize *eligible for payment scheduling*, not paid. |
| **1:15–2:15** | Inspect **`demo_02_quantity_discrepancy.pdf`** (`NEEDS_REVIEW`) in Decision inbox | `demo_02_quantity_discrepancy.pdf` | Show structured discrepancy (`Ordered: 2 units`, `Invoiced: 4 units`, `+2 (+100%)`), real rendered PDF on left, contextual next step, and unchanged PO balance (`$1,500.00`). |
| **2:15–2:55** | Switch to **Rejected** filter → show `demo_03_duplicate.pdf` and `demo_04_exceeds_po_balance.pdf` | `demo_03`, `demo_04` | Show duplicate hash rejection referencing Run `#1`, and cumulative PO balance rejection (`$9,000.00 > $8,400.00` available, `+$600.00` over balance). Zero balance consumed. |
| **2:55–3:45** | Show **`demo_05_scanned_ocr.pdf`** (OCR) and **`demo_06_unfamiliar_ai_assisted.pdf`** (Groq Hybrid) | `demo_05`, `demo_06` | Highlight deterministic-first hybrid architecture: Tesseract OCR runs locally inside the 512 MB container (`12.9s`, `8/8` header/financial fields verified), and Groq `openai/gpt-oss-120b` is invoked selectively only when deterministic extraction misses an unlabeled layout (`1.8s`). |
| **3:45–4:25** | Toggle **Document view** → **Text** accessible alternative → **Purchase orders** | — | Show inspection modes for AP accessibility, PO balance tracking across runs, and read-only guardrails. |
| **4:25–5:00** | Open **Overview** & **Execution history** | — | Close with real persisted metrics (`0` failures, `46/46` regression tests, `100%` hybrid evaluation on 20 synthetic PDFs) and honest limitations (synthetic data, PO-only matching, no real payments, ephemeral free-tier hosting). |

*Release candidate frozen after live verification. No video recorded and no application submitted.*
