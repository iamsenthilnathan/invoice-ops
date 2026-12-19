import { ArrowRight, Info } from 'lucide-react';
import type { DashboardSummary, RunSummary } from '../types/api';
import { formatDuration, formatMoney, formatRuleName } from '../utils/format';
import type { InboxFilter } from './DecisionInbox';

interface OverviewViewProps {
  summary: DashboardSummary | null;
  runs: RunSummary[];
  loading: boolean;
  error: string | null;
  onNavigateInbox: (filter: InboxFilter) => void;
  onRetry: () => void;
}

export function OverviewView({
  summary,
  runs,
  loading,
  error,
  onNavigateInbox,
  onRetry,
}: OverviewViewProps) {
  if (loading && !summary) {
    return (
      <section className="page-panel">
        <div className="state-center">
          <p className="state-desc">Loading operational summary…</p>
        </div>
      </section>
    );
  }

  if (error || !summary) {
    return (
      <section className="page-panel">
        <div className="state-center">
          <p className="state-title">Unable to load overview metrics</p>
          <p className="state-desc">{error || 'Backend summary unavailable.'}</p>
          <button type="button" className="btn-secondary" onClick={onRetry}>
            Retry
          </button>
        </div>
      </section>
    );
  }

  const currencyEntries = Object.entries(summary.approved_value_by_currency_cents);
  const reviewReasons = Object.entries(summary.review_reasons_breakdown).sort((a, b) => b[1] - a[1]);
  const autoPct = `${(summary.automatic_decision_rate * 100).toFixed(1)}%`;

  const withAiCount = runs.filter(
    (r) => r.extraction_method && (r.extraction_method.includes('HYBRID') || r.extraction_method.includes('LLM')),
  ).length;
  const withoutAiCount = runs.filter(
    (r) => r.extraction_method && !r.extraction_method.includes('HYBRID') && !r.extraction_method.includes('LLM'),
  ).length;

  return (
    <section className="page-panel" aria-label="Operational overview">
      <header className="page-header">
        <div>
          <h1 className="page-title">Overview</h1>
          <p className="page-subtitle">
            Live operational snapshot derived from persisted invoice validation runs.
          </p>
        </div>
      </header>

      <div className="page-scroll">
        <div className="metrics-strip">
          <div className="metric-block">
            <div className="metric-label">Invoices processed</div>
            <div className="metric-value">{summary.total_invoices_processed}</div>
            <div className="metric-hint">
              {summary.processing_count > 0
                ? `${summary.processing_count} currently active`
                : 'All runs completed'}
            </div>
          </div>

          <div className="metric-block">
            <div className="metric-label">Needs review</div>
            <div className="metric-value" style={{ color: summary.needs_review_count > 0 ? 'var(--color-review)' : undefined }}>
              {summary.needs_review_count}
            </div>
            <div className="metric-hint">Routed for human inspection</div>
          </div>

          <div className="metric-block">
            <div className="metric-label">Approved</div>
            <div className="metric-value" style={{ color: 'var(--color-approved)' }}>
              {summary.approved_count}
            </div>
            <div className="metric-hint">Eligible for payment processing</div>
          </div>

          <div className="metric-block">
            <div className="metric-label">Rejected</div>
            <div className="metric-value" style={{ color: summary.rejected_count > 0 ? 'var(--color-rejected)' : undefined }}>
              {summary.rejected_count}
            </div>
            <div className="metric-hint">
              {summary.failed_count > 0
                ? `${summary.failed_count} technical failure(s) separate`
                : 'Blocked by policy rules'}
            </div>
          </div>
        </div>

        <div className="overview-grid">
          {/* Actionable section first: Where attention is needed */}
          <div className="section-card">
            <div className="section-card-header">
              <h2 className="section-card-title">Where attention is needed</h2>
              <button
                type="button"
                className="btn-secondary"
                style={{ height: 30, padding: '0 10px', fontSize: 12 }}
                onClick={() => onNavigateInbox('NEEDS_REVIEW')}
              >
                Open review queue
              </button>
            </div>
            <div>
              {reviewReasons.length === 0 && summary.rejected_count === 0 && summary.failed_count === 0 ? (
                <div className="section-card-body" style={{ color: 'var(--color-text-secondary)', fontSize: 13 }}>
                  No exceptions require attention right now.
                </div>
              ) : (
                <>
                  {reviewReasons.map(([rule, count]) => (
                    <button
                      key={rule}
                      type="button"
                      className="attention-row"
                      onClick={() => onNavigateInbox('NEEDS_REVIEW')}
                    >
                      <div>
                        <div style={{ fontSize: 13.5, fontWeight: 500, color: 'var(--color-text-primary)' }}>
                          {formatRuleName(rule)}
                        </div>
                        <div style={{ fontSize: 12, color: 'var(--color-text-secondary)' }}>
                          Needs review · {count} {count === 1 ? 'invoice' : 'invoices'}
                        </div>
                      </div>
                      <ArrowRight size={15} color="var(--color-text-muted)" />
                    </button>
                  ))}

                  {summary.rejected_count > 0 && (
                    <button
                      type="button"
                      className="attention-row"
                      onClick={() => onNavigateInbox('REJECTED')}
                    >
                      <div>
                        <div style={{ fontSize: 13.5, fontWeight: 500, color: 'var(--color-text-primary)' }}>
                          Rejected by policy checks
                        </div>
                        <div style={{ fontSize: 12, color: 'var(--color-text-secondary)' }}>
                          Rejected · {summary.rejected_count} {summary.rejected_count === 1 ? 'invoice' : 'invoices'}
                        </div>
                      </div>
                      <ArrowRight size={15} color="var(--color-text-muted)" />
                    </button>
                  )}
                </>
              )}
            </div>
          </div>

          {/* Right column: Approved value by currency & operational efficiency */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>
            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">Approved value by currency</h2>
              </div>
              <div className="section-card-body">
                {currencyEntries.length === 0 ? (
                  <p style={{ margin: 0, fontSize: 13, color: 'var(--color-text-secondary)' }}>
                    No approved invoices recorded yet.
                  </p>
                ) : (
                  <div className="ledger-rows">
                    {currencyEntries.map(([cur, cents]) => (
                      <div className="ledger-row" key={cur}>
                        <span className="ledger-label">{cur}</span>
                        <span className="ledger-value" style={{ fontSize: 16 }}>
                          {formatMoney(cents, cur)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
                <p className="balance-status-note">
                  <Info size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Currencies are displayed separately and never combined into a single total.
                </p>
              </div>
            </div>

            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">Automation performance</h2>
              </div>
              <div className="section-card-body">
                <div className="ledger-rows">
                  <div className="ledger-row">
                    <span className="ledger-label">Automatic decision rate</span>
                    <span className="ledger-value">{autoPct}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Processed without AI assistance</span>
                    <span className="ledger-value">{withoutAiCount}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Required AI assistance</span>
                    <span className="ledger-value">{withAiCount}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Requiring human review</span>
                    <span className="ledger-value">{summary.needs_review_count}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Median processing duration</span>
                    <span className="ledger-value">
                      {formatDuration(summary.median_processing_duration_ms)}
                    </span>
                  </div>
                </div>
                <p className="balance-status-note">
                  Automatic decision rate equals (Approved + Rejected) ÷ all completed runs (excluding active and failed technical runs).
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
