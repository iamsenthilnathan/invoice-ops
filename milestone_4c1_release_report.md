# Milestone 4C.1: Release Candidate Report

## 1. Final Test Results
- **Backend regression suite:** **`46 passed, 0 failed, 0 skipped`** in `10.68s` (`pytest backend/tests -v`).
- **Frontend production build:** `tsc -b && vite build` passed in `3.02s` (zero TypeScript errors).
- **Hybrid extraction evaluation (`backend/test_pdfs_hybrid/`, Milestone 4A.2):**
  - Field accuracy: **`90/90 (100.0%)`**
  - Critical-field accuracy: **`79/79 (100.0%)`**
  - Decision accuracy: **`20/20 (100.0%)`**
  - False approvals: **`0`** | False rejections: **`0`** | Unnecessary reviews: **`0`**
  - Live Groq invocations: **`5/20 (25%)`** | Requests: **`5`** | Total tokens: **`6,915`**

## 2. Accessibility Findings
- Verified via live Chrome DevTools Protocol (CDP) checks:
  - Landmarks `aside`, `nav`, `main` present
  - `unnamedButtons: 0`, `unlabeledInputs: 0`
  - Table headers use `scope="col"`
  - `Escape` closes the Upload dialog with focus restoration
  - Arrow keys resize the split pane
  - `Text` toggle provides an accessible extracted-text alternative to the PDF `<canvas>`
  - `@media (prefers-reduced-motion: reduce)` enabled globally
  - `CONSOLE_ERRORS: 0`, `overflow=false` across all captured views
- **Limitation:** Full `axe-core` CLI sweep and manual NVDA/VoiceOver screen-reader testing were not executed in this environment; automated DOM checks alone do not constitute full WCAG 2.2 AA certification.

## 3. Deployment Recommendation & Free-Tier Hosting Limitations
- **Recommended free-tier hosting:** **Render Free Web Service (Docker)** via [render.yaml](render.yaml) and multi-stage [Dockerfile](Dockerfile) (single container serving FastAPI `/api` + built React SPA + automatic HTTPS + `/api/health` checks).
- **Alternatives:** Hugging Face Spaces (Docker, 16 GB RAM free) or Railway trial credit.
- **Important free-tier hosting limitations:**
  - Free Render containers **sleep after 15 minutes of inactivity** (~30–60s cold start).
  - Free container filesystem is **ephemeral**: SQLite DB (`/tmp/invoice_to_decision.db`) and uploaded PDFs (`/tmp/uploads`) reset on redeploy or spin-down (seed POs re-initialize automatically on startup). For durable persistence, attach a paid persistent disk or migrate to hosted Postgres.
  - Per-IP upload rate limit (`UPLOAD_RATE_LIMIT_PER_MIN=15`) and `X-Content-Type-Options: nosniff` header are configured to protect the public demo against quota abuse.
  - Keep `LLM_API_KEY` solely in the host's secret environment variable store (never in Git or frontend bundles).

## 4. Demonstration Sequence (`backend/demo_invoices/`)
All 6 **synthetic demo invoices** are downloadable directly inside the **Upload invoice** dialog via `GET /api/samples`:
1. `demo_01_clean_approved.pdf` → **`APPROVED`** (consumes `$1,600.00` of `PO-2026-1001`)
2. `demo_02_quantity_discrepancy.pdf` → **`NEEDS_REVIEW`** (4 units billed vs. 2 ordered)
3. `demo_03_duplicate.pdf` → **`REJECTED`** (SHA-256 duplicate of `demo_01` under a different filename)
4. `demo_04_exceeds_po_balance.pdf` → **`REJECTED`** (`$8,000.00` exceeds remaining PO balance)
5. `demo_05_scanned_ocr.pdf` → **`APPROVED`** (image-only PDF processed via OCR fallback)
6. `demo_06_unfamiliar_ai_assisted.pdf` → **`APPROVED`** via `PDF_TEXT+HYBRID(groq)` (unlabeled layout recovered by live Groq)

## 5. Screenshot Locations
Saved in `screenshots/`:
- `01_decision_inbox_review_1440.png`
- `02_approved_1440.png`
- `03_rejected_balance_1440.png`
- `04_document_view_1440.png`
- `05_accessible_text_alt_1440.png`
- `06_upload_dialog_1440.png`
- `07_all_invoices_1440.png`
- `08_po_detail_1440.png`
- `09_overview_1440.png`
- `10_execution_history_1440.png`
- `11_review_1280.png`
- `12_approved_1280.png`
- **`contact_sheet.png`** (2016×1832 overview grid)

## 6. Remaining Blockers / Pre-Deployment Checklist
- No code blockers for local or free-tier demo deployment.
- Public deployment has **not** been executed; to deploy on Render, push the repo to GitHub, connect `render.yaml`, and enter your free-tier Groq `LLM_API_KEY` in the Render dashboard.
- Remind reviewers not to upload real or confidential vendor invoices.
