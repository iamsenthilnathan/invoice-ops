# Milestone 4B: Accessible Decision Intelligence Report

## 1. UX Changes & Reasoning
1. **Deterministic, Evidence-Grounded Decision Intelligence** (`frontend/src/utils/discrepancies.ts`):
   - Replaced generic rule summaries with calm, plain-language templates across quantity mismatches (*"The supplier billed for 2 additional units."*), unit price discrepancies, missing POs, conflicting POs, duplicate invoices, vendor/currency mismatches, insufficient PO balance, arithmetic inconsistencies, and incomplete line-item extraction.
   - Added restrained comparison bars alongside explicit tabular numerals (`Ordered`, `Invoiced`, `Difference`) and contextual `Next step` guidance per exception.
   - Zero additional LLM calls — explanations are deterministic, consistent, and auditable.
2. **Decision View / Document View Inspection Modes** (`DecisionWorkspace.tsx`, `PdfInspector.tsx`):
   - Added a segmented toggle (`Decision view` `44% / 56%` vs `Document view` `66% / 34%`) preserving selected invoice, page number, and zoom.
   - Added a `Text` toggle on the PDF toolbar displaying an accessible extracted-text alternative to the `<canvas>` PDF renderer for screen-reader and keyboard users.
3. **Coherent Execution History & Overview** (`ExecutionHistoryView.tsx`, `OverviewView.tsx`, `format.ts`):
   - Collapsed paired `STARTED`/`COMPLETED` events into one clean row per stage (`collapseStageEvents`) and mapped internal `VALIDATION` to `"Checking against purchase requirements"`.
   - Added contextual AI-assistance descriptions (`describeExtractionMethod`) so deterministic/OCR runs are never presented as AI activity.
   - Updated Overview `Automation performance` with real persisted counts: `Processed without AI assistance`, `Required AI assistance`, `Requiring human review`, `Automatic decision rate`, and `Median processing duration`.
4. **Discount Normalization Audit** (`backend/app/services/extractor.py`):
   - Negative `discount_amount` values are now normalized with `abs()` **only** when the source evidence line carries explicit discount/credit semantics (`discount`, `less`, `rebate`, `credit`); otherwise flagged `AMBIGUOUS` for human review.

## 2. Screenshots Captured (Artifact Directory)
- `m4b_review_decision_view.png` — Needs review in `Decision view`
- `m4b_review_document_view.png` — Needs review in `Document view` (66% PDF width)
- `m4b_text_alt.png` — Accessible extracted-text alternative to PDF canvas
- `m4b_approved.png` — Approved experience (with goods-receipt / payment-control caveat)
- `m4b_rejected.png` — Rejected experience (distinct from technical failure)
- `m4b_overview.png` — Overview with `Where attention is needed` and `Automation performance`
- `m4b_execution_history.png` — Consolidated 8-stage timeline with technical details collapsed

## 3. Accessibility Audit Results (Automated CDP Checks)
- **Landmarks:** `aside`, `nav`, `main` all present (`true`).
- **Unnamed buttons:** `0`.
- **Unlabeled inputs/selects:** `0`.
- **Table headers with `scope="col"`:** Verified (`4` on Execution History view).
- **Keyboard support:** `Escape` closes Upload dialog with focus restoration; arrow keys resize split pane; `Enter`/`Space` open table rows; `aria-pressed` used on `Decision view`/`Document view` and `Text` toggles.
- **Reduced motion:** `@media (prefers-reduced-motion: reduce)` enabled globally.
- **Overflow & Console:** `overflow=false` on all 7 screens; `CONSOLE_ERRORS: 0`.
- **Note:** Automated checks do not constitute a full WCAG 2.2 AA certification; screen-reader testing with NVDA/VoiceOver and real-user testing remain recommended before production deployment.

## 4. Internal Heuristic Usability Walkthrough
*(Internal heuristic review, not external user research.)*
1. **Upload an invoice:** 2 clicks (`Upload invoice` → `Choose file` → `Upload & process invoice`).
2. **Understand approval:** Immediate `24px` outcome headline + `$4,000.00` amount + payment-control caveat.
3. **Identify why review is needed:** Plain-language headline + `"The supplier billed for 2 additional units."` + comparison bar.
4. **Locate source evidence:** Click any extraction evidence row to jump to source page + verbatim excerpt banner, or switch to `Text` view.
5. **Find matching PO:** Click PO row in `Purchase orders` to view line items, utilization bar, and linked invoices.
6. **Check remaining balance:** Single coherent PO balance ledger clearly separating recorded vs. consumed balance.
7. **Identify rejection reason:** Distinct red semantic outcome + formatted `$6,400.00` + `"This invoice did not pass validation. No balance has been consumed."`
8. **Invalid upload recovery:** Specific inline alert; selected file preserved on recoverable network errors.
9. **Keyboard-only flow:** All primary controls reachable via `Tab`, dialogs dismiss with `Escape`, split pane resizes with Arrow keys.

## 5. Regression & Build Results
- **Backend regression suite:** **`46 passed, 0 failed, 0 skipped`** in `10.51s` (added `test_negative_discount_without_semantic_evidence_flagged_ambiguous`).
- **Frontend production build:** `tsc -b && vite build` passed in `3.13s` with zero TypeScript errors.

## 6. Files Changed
- **Backend:** `backend/app/services/extractor.py`, `backend/tests/test_milestone4a2_hybrid.py`
- **Frontend:** `frontend/src/utils/format.ts`, `frontend/src/utils/discrepancies.ts`, `frontend/src/components/PdfInspector.tsx`, `frontend/src/components/DecisionWorkspace.tsx`, `frontend/src/components/ExecutionHistoryView.tsx`, `frontend/src/components/OverviewView.tsx`, `frontend/src/App.tsx`
- **Report:** `milestone_4b_ux_report.md`

## 7. Known Limitations
- Bounding-box PDF highlight coordinates are not persisted by the extractor, so evidence links jump to the source page and show the verbatim excerpt banner without fabricated highlight boxes.
- Manual decision overrides, payment execution, goods receipt verification, and automated vendor communication remain intentionally out of scope.
- Public deployment has not been performed.
