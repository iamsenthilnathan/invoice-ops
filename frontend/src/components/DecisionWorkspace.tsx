import { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  FileSearch,
  Info,
  PanelLeftOpen,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { ExtractedField, RunDetail } from '../types/api';
import { buildStructuredDiscrepancies } from '../utils/discrepancies';
import {
  collapseStageEvents,
  describeExtractionMethod,
  formatDuration,
  formatHumanMoneyInText,
  formatMoney,
  formatPassRuleName,
  formatShortTime,
  formatStatusLabel,
} from '../utils/format';
import { PdfInspector, type ActiveEvidenceRef } from './PdfInspector';
import { StatusIcon } from './StatusBadge';

interface DecisionWorkspaceProps {
  run: RunDetail | null;
  loading: boolean;
  error: string | null;
  inboxCollapsed: boolean;
  onExpandInbox: () => void;
  onRetry: () => void;
}

function getHeaderSubtitle(run: RunDetail, discrepancyCount: number): string {
  if (run.status === 'APPROVED') {
    return 'Invoice passed all required checks';
  }
  if (run.status === 'NEEDS_REVIEW') {
    if (discrepancyCount === 1) return '1 discrepancy requires attention';
    if (discrepancyCount > 1) return `${discrepancyCount} discrepancies require attention`;
    return 'This invoice requires manual review';
  }
  if (run.status === 'REJECTED') {
    const raw = run.decision_reasons[0] || 'Invoice did not meet approval requirements';
    return formatHumanMoneyInText(raw);
  }
  if (run.status === 'FAILED') {
    return run.error_message || 'Processing encountered an operational error';
  }
  return `Processing (${run.current_stage})`;
}

export function DecisionWorkspace({
  run,
  loading,
  error,
  inboxCollapsed,
  onExpandInbox,
  onRetry,
}: DecisionWorkspaceProps) {
  const splitRef = useRef<HTMLDivElement | null>(null);
  const [viewMode, setViewMode] = useState<'decision' | 'document'>('decision');
  const [leftPct, setLeftPct] = useState(44);
  const [dragging, setDragging] = useState(false);

  // Progressive disclosure state
  const [passedOpen, setPassedOpen] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [expandedCheck, setExpandedCheck] = useState<string | null>(null);
  const [targetPage, setTargetPage] = useState<number | null>(null);
  const [activeEvidence, setActiveEvidence] = useState<ActiveEvidenceRef | null>(null);

  // Reset disclosure defaults cleanly on invoice switch
  useEffect(() => {
    setTargetPage(null);
    setActiveEvidence(null);
    setExpandedCheck(null);
    setEvidenceOpen(false);
    setHistoryOpen(false);
    setPassedOpen(run?.status === 'APPROVED');
  }, [run?.id, run?.status]);

  // Split-pane resize handlers
  const onPointerMove = useCallback(
    (e: MouseEvent) => {
      if (!dragging || !splitRef.current) return;
      const rect = splitRef.current.getBoundingClientRect();
      const rawPct = ((e.clientX - rect.left) / rect.width) * 100;
      setLeftPct(Math.min(70, Math.max(28, rawPct)));
    },
    [dragging],
  );

  const onPointerUp = useCallback(() => setDragging(false), []);

  useEffect(() => {
    if (!dragging) return;
    window.addEventListener('mousemove', onPointerMove);
    window.addEventListener('mouseup', onPointerUp);
    return () => {
      window.removeEventListener('mousemove', onPointerMove);
      window.removeEventListener('mouseup', onPointerUp);
    };
  }, [dragging, onPointerMove, onPointerUp]);

  if (loading && !run) {
    return (
      <section className="workspace-panel">
        <div className="state-center">
          <p className="state-desc">Loading decision workspace…</p>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section className="workspace-panel">
        <div className="state-center">
          <XCircle size={22} strokeWidth={1.65} color="var(--color-rejected)" />
          <p className="state-title">Could not load invoice details</p>
          <p className="state-desc">{error}</p>
          <button type="button" className="btn-secondary" onClick={onRetry}>
            Retry
          </button>
        </div>
      </section>
    );
  }

  if (!run) {
    return (
      <section className="workspace-panel">
        <div className="state-center">
          <FileSearch size={24} strokeWidth={1.5} color="var(--color-text-muted)" />
          <p className="state-title">Select an invoice to inspect</p>
          <p className="state-desc">
            Choose an item from the Decision inbox to review the uploaded PDF alongside its purchase order match and validation evidence.
          </p>
        </div>
      </section>
    );
  }

  const discrepancies = buildStructuredDiscrepancies(run.validation_results);
  const passedChecks = run.validation_results.filter((c) => c.outcome === 'PASS');
  const consolidatedStages = collapseStageEvents(run.events);
  const extractionDesc = describeExtractionMethod(run.extraction_method);
  const subtitle = getHeaderSubtitle(run, discrepancies.length);
  const statusCls = run.status.toLowerCase();
  const isApproved = run.status === 'APPROVED';

  // Extraction evidence fields
  const payload = run.extracted_payload;
  const evidenceFields: { label: string; field: ExtractedField<unknown> }[] = [];
  if (payload) {
    const entries: [string, ExtractedField<unknown> | undefined][] = [
      ['Vendor name', payload.vendor_name],
      ['Tax ID', payload.vendor_tax_id],
      ['Invoice number', payload.invoice_number],
      ['Invoice date', payload.invoice_date],
      ['PO reference', payload.po_number],
      ['Currency', payload.currency],
      ['Subtotal', payload.subtotal],
      ['Tax amount', payload.tax_amount],
      ['Discount', payload.discount_amount],
      ['Total amount', payload.total_amount],
    ];
    for (const [label, field] of entries) {
      if (field && (field.value !== null || field.status === 'MISSING')) {
        evidenceFields.push({ label, field });
      }
    }
  }

  // PO balance calculations
  const po = run.matched_purchase_order;
  const cur = run.currency || po?.currency || 'USD';
  const availBefore = run.po_balance_before_cents ?? po?.remaining_balance_cents ?? null;
  const prevApproved =
    po && availBefore !== null
      ? Math.max(0, po.total_amount_cents - availBefore)
      : po?.invoiced_amount_cents ?? 0;
  const poTotal = po?.total_amount_cents ?? 0;
  const approvedPct = poTotal > 0 ? Math.min(100, (prevApproved / poTotal) * 100) : 0;
  const currentPct =
    poTotal > 0 && isApproved && run.total_amount_cents
      ? Math.min(100 - approvedPct, (run.total_amount_cents / poTotal) * 100)
      : 0;

  return (
    <section className="workspace-panel" aria-label="Invoice decision workspace">
      {/* 1. Outcome-first Decision Header */}
      <header className="decision-header">
        <div className="decision-header-top">
          <div className="decision-header-left">
            {inboxCollapsed && (
              <button
                type="button"
                className="icon-btn bordered"
                onClick={onExpandInbox}
                aria-label="Expand decision inbox"
                title="Show decision inbox"
                style={{ marginTop: 2 }}
              >
                <PanelLeftOpen size={16} strokeWidth={1.65} />
              </button>
            )}
            <div style={{ minWidth: 0 }}>
              <div className="decision-outcome-row">
                <span className={`inbox-status-icon ${statusCls}`} style={{ width: 28, height: 28, marginTop: 0 }}>
                  <StatusIcon status={run.status} size={16} />
                </span>
                <h2 className={`decision-headline ${statusCls}`}>
                  {formatStatusLabel(run.status)}
                </h2>
              </div>
              <p className="decision-subtitle">{subtitle}</p>
              <div className="decision-meta-line">
                {run.vendor_name || 'Unknown vendor'} · {run.invoice_number || run.file_name}
                {run.po_number ? ` · ${run.po_number}` : ''}
                {run.duration_ms !== null ? ` · ${run.duration_ms} ms` : ''}
              </div>
            </div>
          </div>

          <div className="decision-header-right">
            <div className="decision-amount">{formatMoney(run.total_amount_cents, cur)}</div>
            <div className="decision-amount-sub">{cur} invoice amount</div>
            <div
              role="group"
              aria-label="Inspection mode"
              style={{
                display: 'inline-flex',
                marginTop: 8,
                padding: 2,
                borderRadius: 8,
                background: 'var(--color-surface-subtle)',
                border: '1px solid var(--color-border)',
                gap: 2,
              }}
            >
              <button
                type="button"
                className={`tab-btn ${viewMode === 'decision' ? 'active' : ''}`}
                aria-pressed={viewMode === 'decision'}
                onClick={() => {
                  setViewMode('decision');
                  setLeftPct(44);
                }}
              >
                Decision view
              </button>
              <button
                type="button"
                className={`tab-btn ${viewMode === 'document' ? 'active' : ''}`}
                aria-pressed={viewMode === 'document'}
                onClick={() => {
                  setViewMode('document');
                  setLeftPct(66);
                }}
              >
                Document view
              </button>
            </div>
          </div>
        </div>
      </header>

      {/* Resizable Split-Pane */}
      <div className="split-pane" ref={splitRef}>
        <div style={{ width: `${leftPct}%`, display: 'flex', minWidth: 260 }}>
          <PdfInspector
            documentUrl={api.getRunDocumentUrl(run.id)}
            fileName={run.file_name}
            targetPage={targetPage}
            activeEvidence={activeEvidence}
            onClearEvidence={() => setActiveEvidence(null)}
            accessibleTextLines={evidenceFields.map(
              ({ label, field }) => `${label}: ${field.value ?? 'Not found'}${field.evidence ? ` — "${field.evidence}"` : ''}`,
            )}
          />
        </div>

        <div
          className={`resize-handle ${dragging ? 'dragging' : ''}`}
          role="separator"
          aria-orientation="vertical"
          aria-label="Resize PDF and evidence panes"
          aria-valuemin={28}
          aria-valuemax={70}
          aria-valuenow={Math.round(leftPct)}
          tabIndex={0}
          onMouseDown={() => setDragging(true)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowLeft') setLeftPct((p) => Math.max(28, p - 4));
            if (e.key === 'ArrowRight') setLeftPct((p) => Math.min(70, p + 4));
          }}
        />

        <div className="evidence-pane">
          {/* 2. Discrepancies or rejection reasons */}
          {discrepancies.length > 0 && (
            <section className="ev-section" aria-label="Discrepancies">
              <div className="ev-section-header">
                <h3 className="ev-section-title">
                  {run.status === 'REJECTED' ? 'Rejection reasons' : 'Discrepancies'}
                </h3>
                <span className="ev-section-meta">
                  {discrepancies.length} {discrepancies.length === 1 ? 'issue' : 'issues'}
                </span>
              </div>

              <div className="discrepancy-list">
                {discrepancies.map((item) => (
                  <div
                    key={item.id}
                    className={`discrepancy-item ${item.severity === 'fail' ? 'fail' : ''}`}
                  >
                    <h4 className="discrepancy-title">{item.title}</h4>
                    {item.summary && (
                      <p className="discrepancy-context" style={{ color: 'var(--color-text-primary)', marginBottom: 4 }}>
                        {item.summary}
                      </p>
                    )}
                    {item.context && <p className="discrepancy-context">{item.context}</p>}
                    {item.description && !item.summary && (
                      <p className="discrepancy-context" style={{ color: 'var(--color-text-primary)' }}>
                        {item.description}
                      </p>
                    )}

                    {(item.expectedValue || item.observedValue || item.diffValue) && (
                      <div className="discrepancy-metrics">
                        {item.expectedValue && (
                          <div>
                            <div className="metric-col-label">{item.expectedLabel || 'Expected'}</div>
                            <div className="metric-col-value">{item.expectedValue}</div>
                          </div>
                        )}
                        {item.observedValue && (
                          <div>
                            <div className="metric-col-label">{item.observedLabel || 'Invoiced'}</div>
                            <div className="metric-col-value">{item.observedValue}</div>
                          </div>
                        )}
                        {item.diffValue && (
                          <div>
                            <div className="metric-col-label">{item.diffLabel || 'Difference'}</div>
                            <div
                              className={`metric-col-value ${
                                item.severity === 'fail' ? 'diff-fail' : 'diff-warn'
                              }`}
                            >
                              {item.diffValue}
                            </div>
                          </div>
                        )}
                        {item.compareRatio && (
                          <div style={{ gridColumn: '1 / -1', display: 'flex', flexDirection: 'column', gap: 4, marginTop: 2 }} aria-hidden="true">
                            <div style={{ height: 5, borderRadius: 99, background: 'var(--color-border)', overflow: 'hidden' }}>
                              <div style={{ height: '100%', width: `${item.compareRatio.expectedPct}%`, background: 'var(--color-text-secondary)', borderRadius: 99 }} />
                            </div>
                            <div style={{ height: 5, borderRadius: 99, background: 'var(--color-border)', overflow: 'hidden' }}>
                              <div
                                style={{
                                  height: '100%',
                                  width: `${item.compareRatio.observedPct}%`,
                                  background: item.severity === 'fail' ? 'var(--color-rejected)' : 'var(--color-review-accent)',
                                  borderRadius: 99,
                                }}
                              />
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                    {item.nextStep && (
                      <p style={{ margin: '8px 0 0', fontSize: 12.5, color: 'var(--color-text-secondary)' }}>
                        <strong>Next step:</strong> {item.nextStep}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* 3. Recommended next action */}
          <section className="ev-section" aria-label="Recommended next action">
            <h3 className="ev-section-title">Recommended next action</h3>
            <div className="next-action-callout">
              <ArrowRight
                size={16}
                strokeWidth={1.85}
                color="var(--color-text-secondary)"
                style={{ marginTop: 2, flexShrink: 0 }}
              />
              <div>
                <div>
                  {run.recommended_next_action ||
                    'Review validation outcomes before taking further action.'}
                </div>
                {isApproved && (
                  <div className="next-action-note">
                    <Info size={12} strokeWidth={1.75} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                    Approval means eligible for payment scheduling. It does not indicate payment has been executed or goods receipt has been verified.
                  </div>
                )}
              </div>
            </div>
          </section>

          {/* 4. Purchase order balance (single coherent breakdown + segmented bar) */}
          {po && (
            <section className="ev-section" aria-label="Purchase order balance">
              <div className="ev-section-header">
                <h3 className="ev-section-title">Purchase order · {po.po_number}</h3>
                <span className="ev-section-meta">{po.currency}</span>
              </div>

              <div>
                <div className="po-balance-bar" aria-hidden="true">
                  <div className="po-bar-approved" style={{ width: `${approvedPct}%` }} />
                  {currentPct > 0 && (
                    <div className="po-bar-current" style={{ width: `${currentPct}%` }} />
                  )}
                </div>
                <div className="po-balance-legend">
                  <span>
                    <span className="legend-dot" style={{ background: 'var(--color-text-primary)' }} />
                    Previously approved
                  </span>
                  {currentPct > 0 && (
                    <span>
                      <span className="legend-dot" style={{ background: 'var(--color-approved)' }} />
                      This invoice
                    </span>
                  )}
                  <span>
                    <span className="legend-dot" style={{ background: 'var(--color-border-strong)' }} />
                    Available
                  </span>
                </div>

                <div className="ledger-rows">
                  <div className="ledger-row">
                    <span className="ledger-label">Original value</span>
                    <span className="ledger-value">{formatMoney(po.total_amount_cents, po.currency)}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Previously approved</span>
                    <span className="ledger-value">{formatMoney(prevApproved, po.currency)}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Available before this run</span>
                    <span className="ledger-value">{formatMoney(availBefore, po.currency)}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Current invoice</span>
                    <span className="ledger-value">{formatMoney(run.total_amount_cents, cur)}</span>
                  </div>
                  <div className="ledger-row total">
                    <span className="ledger-label">
                      {isApproved ? 'Remaining after approval' : 'Recorded remaining balance'}
                    </span>
                    <span className="ledger-value">
                      {formatMoney(
                        run.po_balance_after_cents ?? po.remaining_balance_cents,
                        po.currency,
                      )}
                    </span>
                  </div>
                </div>

                <p className="balance-status-note">
                  {isApproved
                    ? 'Recorded balance updated upon approval.'
                    : run.status === 'NEEDS_REVIEW'
                      ? 'This invoice requires review. No balance has been consumed.'
                      : 'This invoice did not pass validation. No balance has been consumed.'}
                </p>
              </div>
            </section>
          )}

          {/* 5. Passed validation checks (collapsed by default when exceptions exist) */}
          {passedChecks.length > 0 && (
            <section className="ev-section" aria-label="Passed validation checks">
              <button
                type="button"
                className="disclosure-trigger"
                aria-expanded={passedOpen}
                onClick={() => setPassedOpen((o) => !o)}
              >
                <span className="disclosure-left">
                  {passedOpen ? (
                    <ChevronDown size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  ) : (
                    <ChevronRight size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  )}
                  <h3 className="ev-section-title">Passed validation checks</h3>
                </span>
                <span className="ev-section-meta">{passedChecks.length} passed</span>
              </button>

              {passedOpen && (
                <div className="check-list">
                  {passedChecks.map((check, idx) => {
                    const key = `${check.rule_evaluated}-${idx}`;
                    const isOpen = expandedCheck === key;
                    return (
                      <div className="check-item" key={key}>
                        <button
                          type="button"
                          className="check-item-btn"
                          aria-expanded={isOpen}
                          onClick={() => setExpandedCheck((prev) => (prev === key ? null : key))}
                        >
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
                            <CheckCircle2 size={14} strokeWidth={2} color="var(--color-approved)" />
                            <span>{formatPassRuleName(check.rule_evaluated)}</span>
                          </span>
                          <span className="tech-code">{isOpen ? 'Hide' : 'Details'}</span>
                        </button>
                        {isOpen && (
                          <div className="check-details">
                            <div>Observed: {check.observed_value}</div>
                            <div>Expected: {check.expected_value}</div>
                            <div>{check.reason}</div>
                            <div className="tech-code">Rule: {check.rule_evaluated}</div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {/* 6. Extraction evidence */}
          {evidenceFields.length > 0 && (
            <section className="ev-section" aria-label="Extraction evidence">
              <button
                type="button"
                className="disclosure-trigger"
                aria-expanded={evidenceOpen}
                onClick={() => setEvidenceOpen((o) => !o)}
              >
                <span className="disclosure-left">
                  {evidenceOpen ? (
                    <ChevronDown size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  ) : (
                    <ChevronRight size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  )}
                  <h3 className="ev-section-title">Extraction evidence</h3>
                </span>
                <span className="ev-section-meta">{evidenceFields.length} fields</span>
              </button>

              {evidenceOpen && (
                <div className="evidence-list">
                  {evidenceFields.map(({ label, field }) => {
                    const displayVal =
                      field.value === null || field.value === undefined
                        ? 'Not found'
                        : String(field.value);
                    const canJump = Boolean(field.page_number || field.evidence);
                    return (
                      <button
                        key={label}
                        type="button"
                        className="evidence-row"
                        disabled={!canJump}
                        onClick={() => {
                          if (field.page_number) setTargetPage(field.page_number);
                          if (field.evidence) {
                            setActiveEvidence({
                              field: label,
                              pageNumber: field.page_number,
                              excerpt: field.evidence,
                            });
                          }
                        }}
                      >
                        <div style={{ minWidth: 0, flex: 1 }}>
                          <div className="evidence-field-name">{label}</div>
                          <div className="evidence-field-value tabular">{displayVal}</div>
                          {field.evidence && (
                            <div className="evidence-snippet" title={field.evidence}>
                              &ldquo;{field.evidence}&rdquo;
                            </div>
                          )}
                        </div>
                        {field.page_number && (
                          <span className="evidence-page-pill">p.{field.page_number}</span>
                        )}
                      </button>
                    );
                  })}
                  {run.extraction_method && (
                    <div className="tech-code" style={{ paddingTop: 8 }}>
                      Extraction method: {run.extraction_method}
                    </div>
                  )}
                </div>
              )}
            </section>
          )}

          {/* 7. Execution history (chronological vertical timeline) */}
          {run.events.length > 0 && (
            <section className="ev-section" aria-label="Execution history">
              <button
                type="button"
                className="disclosure-trigger"
                aria-expanded={historyOpen}
                onClick={() => setHistoryOpen((o) => !o)}
              >
                <span className="disclosure-left">
                  {historyOpen ? (
                    <ChevronDown size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  ) : (
                    <ChevronRight size={16} strokeWidth={1.65} color="var(--color-text-secondary)" />
                  )}
                  <h3 className="ev-section-title">Execution history</h3>
                </span>
                <span className="ev-section-meta">
                  {consolidatedStages.length} stages
                  {run.duration_ms !== null ? ` · ${formatDuration(run.duration_ms)}` : ''}
                </span>
              </button>

              {historyOpen && (
                <div>
                  <p style={{ margin: '8px 0 12px', fontSize: 12.5, color: 'var(--color-text-secondary)' }}>
                    {extractionDesc.summary}
                  </p>
                  <div className="timeline">
                    {consolidatedStages.map((ev) => (
                      <div className="timeline-item" key={ev.label}>
                        <span
                          className={`timeline-dot ${ev.status.toLowerCase()}`}
                          aria-hidden="true"
                        />
                        <div className="timeline-body">
                          <div className="timeline-top">
                            <span className="timeline-stage">{ev.label}</span>
                            <span className="timeline-meta">
                              {ev.duration_ms !== null ? `${formatDuration(ev.duration_ms)} · ` : ''}
                              {formatShortTime(ev.created_at)}
                            </span>
                          </div>
                          {ev.message && <div className="timeline-msg">{ev.message}</div>}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </section>
          )}
        </div>
      </div>
    </section>
  );
}
