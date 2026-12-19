# Invoice Ops (Invoice-to-Decision)

An AI-assisted Accounts Payable (AP) validation prototype built for Zamp's AI Solutions Associate case study. It accepts vendor invoice PDFs, extracts structured fields using a **deterministic-first hybrid pipeline** (PyMuPDF + subprocess-isolated Tesseract OCR in production + optional Groq LLM assistance), validates them deterministically against persisted purchase orders, and produces explainable `APPROVED`, `NEEDS_REVIEW`, or `REJECTED` recommendations.

**Live public demo:** https://invoice-ops-demo.onrender.com/ *(Render free tier; ephemeral `/tmp` database resets on restart; `PUBLIC_DEMO_MODE=true` restricts uploads to the 6 supplied synthetic samples.)*

> **Important:** This is a **case-study prototype**, not production-ready enterprise financial software. Do **not** upload real or confidential invoices.

## Business Problem & Target User
AP executives spend substantial time cross-checking vendor invoices against purchase orders, catching duplicate bills, reconciling partial deliveries, and deciphering noisy scanned PDFs. Invoice Ops helps an AP executive answer four questions in seconds: *What happened? Why? Can I trust it? What should I do next?*

## Product Workflow
1. **Upload** a PDF invoice (drag-and-drop or file picker, 20 MB max, per-IP rate limited).
2. **Live Execution** polls real persisted backend stages (`Invoice received` → `Reading your invoice` → `Identifying invoice details` → `Verifying extracted information` → `Finding the purchase order` → `Checking for duplicates` → `Checking against purchase requirements` → `Recording the decision`).
3. **Decision Inbox & Workspace** surfaces exceptions first, pairs the rendered PDF (plus an accessible `Text` alternative) with structured discrepancy comparisons, PO balance breakdowns, and verbatim extraction evidence.
4. **Operational Views** provide searchable `All invoices`, read-only `Purchase orders`, `Overview` (`Where attention is needed` + `Automation performance`), and consolidated `Execution history`.

## Architecture
- **Frontend:** React 18 + TypeScript + Vite + `pdfjs-dist` (`frontend/`)
- **Backend:** Python 3.12 + FastAPI + SQLAlchemy + SQLite WAL mode (`backend/`)
- **PDF & OCR:** PyMuPDF native text extraction with per-page OCR fallback for scanned and mixed-page PDFs.
  - **Production container (`OCR_ENGINE=tesseract`):** Subprocess-isolated, grayscale **`tesseract-ocr`** (`OCR_DPI=150`, bounded `25s` timeout) sized for Render Free tier (`512 MB RAM`). RapidOCR is **never** imported or loaded in production; OCR timeouts/errors fail safely (`FAILED`) without silent approval.
  - **Local development (`OCR_ENGINE=auto`):** Uses `tesseract` when installed on `PATH`, falling back to `rapidocr-onnxruntime` otherwise.
- **AI Assistance:** Optional OpenAI-compatible adapter configured for Groq free tier (`openai/gpt-oss-120b`), capped by server-wide `LLM_DAILY_CALL_LIMIT=100` with automatic deterministic fallback.

## Hybrid Extraction Strategy
1. Run deterministic extraction first (`~2 ms`, zero API calls).
2. Invoke Groq **only** when critical fields are missing/ambiguous (excluding genuine conflicting POs in raw text) or when a detected line-item table failed to parse.
3. Preserve verified deterministic values; never let the LLM make approval decisions.
4. Run identical evidence verification safeguards regardless of extraction method:
   - Ground every extracted field against verbatim document text.
   - Flag multiple conflicting PO references directly from raw text.
   - Prevent auto-approval when a line-item table header is detected with zero extracted line items.
   - Normalize negative `discount_amount` signs only when evidence carries discount/credit semantics.
5. Fall back cleanly to deterministic extraction on timeout, rate-limit exhaustion, or malformed JSON.

## Financial Decision Safeguards
- All financial calculations use `Decimal` and integer minor units (cents).
- Concurrency-safe PO balance updates use SQLite `BEGIN IMMEDIATE`.
- Only `APPROVED` invoices consume PO balance; `NEEDS_REVIEW` and `REJECTED` never do.
- Strict validation precedence: duplicate file hash (`REJECTED`) → missing/ambiguous critical fields (`NEEDS_REVIEW`) → conflicting duplicate (`NEEDS_REVIEW`) / identical duplicate (`REJECTED`) → invalid/closed PO, vendor mismatch, currency mismatch, or insufficient PO balance (`REJECTED`) → arithmetic & line-item discrepancies (`NEEDS_REVIEW`) → `APPROVED`.

## Local Setup

### Backend
```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
# Optional: copy backend\.env.example to backend\.env and add a free-tier Groq LLM_API_KEY
uvicorn app.main:app --app-dir backend --reload --port 8000
```

### Frontend
```powershell
npm --prefix frontend install
npm --prefix frontend run dev
```
Open `http://localhost:5173`. Run backend tests with:
```powershell
backend\.venv\Scripts\python.exe -m pytest backend\tests -v
```

## Demonstration Sequence
Download any of the 6 **synthetic demo invoices** directly inside the **Upload invoice** dialog (or from `backend/demo_invoices/`):
1. `demo_01_clean_approved.pdf` → `APPROVED` (consumes `$1,600.00` of `PO-2026-1001`)
2. `demo_02_quantity_discrepancy.pdf` → `NEEDS_REVIEW` (4 units vs. PO quantity 2)
3. `demo_03_duplicate.pdf` → `REJECTED` (SHA-256 duplicate of `demo_01` under a new filename)
4. `demo_04_exceeds_po_balance.pdf` → `REJECTED` (`$9,000.00` exceeds `$8,400.00` remaining PO balance)
5. `demo_05_scanned_ocr.pdf` → `NEEDS_REVIEW` (Tesseract OCR extracts 8/8 header/financial fields; routed safely to review because PO line items are missing)
6. `demo_06_unfamiliar_ai_assisted.pdf` → `NEEDS_REVIEW` via `PDF_TEXT+HYBRID(groq)` (Groq recovers header/financial fields; routed safely to review because PO line items are missing)

> **Shared demo state:** The public Render deployment uses a single shared ephemeral SQLite database with strict duplicate prevention. Re-uploading an already-processed sample returns `REJECTED` (duplicate). **Evaluators can inspect existing processed Runs `#1–#6` directly in the Decision inbox** without re-uploading.

## Evaluation Methodology & Actual Results
Evaluated across controlled **synthetic** corpora (`backend/test_pdfs_hybrid/` and `backend/test_pdfs_independent/`):
- **Hybrid (`backend/test_pdfs_hybrid/`, 20 PDFs):**
  - Field accuracy: **`90/90 (100.0%)`** | Critical-field accuracy: **`79/79 (100.0%)`** | Decision accuracy: **`20/20 (100.0%)`**
  - False approvals: **`0`** | False rejections: **`0`** | Unnecessary reviews: **`0`**
  - Groq invocations: **`5/20 (25%)`** | API requests: **`5`** | Total tokens: **`6,915`** | Median / p95 latency: **`2 ms / 3,118 ms`**
- **Deterministic-only (`backend/test_pdfs_hybrid/`):** `70/90` field accuracy, `16/20` decision accuracy, `0` false approvals, `4` unnecessary reviews.
- **Groq-first (`backend/test_pdfs_independent/`, Milestone 4A.1):** `90/91` field accuracy, `15/20` decision accuracy, `3` false approvals (subsequently prevented by Milestone 4A.2 universal safeguards).
- Full reports: [milestone_4a_reliability_report.md](milestone_4a_reliability_report.md), [milestone_4a1_reliability_report.md](milestone_4a1_reliability_report.md), [milestone_4a2_hybrid_report.md](milestone_4a2_hybrid_report.md), [milestone_4b_ux_report.md](milestone_4b_ux_report.md), [milestone_4c1_release_report.md](milestone_4c1_release_report.md), [milestone_4c2_deployment_report.md](milestone_4c2_deployment_report.md).

## Explicit Disclosures & Known Limitations
- **Synthetic evaluation data:** All reported accuracy figures come from controlled synthetic PDFs and must **not** be generalized to arbitrary real-world vendor invoices.
- **PO-only matching:** No goods receipt (3-way match) verification is performed.
- **No payment execution:** `APPROVED` indicates eligibility for further payment processing, not that payment occurred.
- **Read-only review workflow:** Manual override, exception resolution, snooze, and vendor messaging are intentionally out of scope.
- **Free-tier AI limitations:** Live Groq calls are subject to free-tier TPM/RPM limits; retries and deterministic fallback protect validation integrity.
- **Accessibility testing scope:** Live `axe-core` 4.10.2 audit on the deployed, populated Decision inbox returned **`0` violations** (`38` rules passed, `2` incomplete, `0` console errors; see [milestone_4c2_deployment_report.md](milestone_4c2_deployment_report.md)). Full WCAG 2.2 AA certification still requires manual screen-reader testing with NVDA/VoiceOver and real users.
