import { useEffect, useRef } from 'react';
import { AlertCircle, Inbox, PanelLeftClose, Search } from 'lucide-react';
import type { DecisionStatus, RunDetail, RunSummary } from '../types/api';
import {
  derivePrimaryHeadline,
  formatMoney,
  formatRelativeTime,
} from '../utils/format';
import { StatusIcon } from './StatusBadge';

export type InboxFilter = 'ALL' | 'NEEDS_REVIEW' | 'REJECTED' | 'APPROVED' | 'PROCESSING';

interface DecisionInboxProps {
  runs: RunSummary[];
  runDetailsById: Record<number, RunDetail>;
  filter: InboxFilter;
  onFilterChange: (filter: InboxFilter) => void;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  selectedRunId: number | null;
  onSelectRun: (runId: number) => void;
  onCollapseInbox: () => void;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

const TABS: { id: InboxFilter; label: string }[] = [
  { id: 'ALL', label: 'All' },
  { id: 'NEEDS_REVIEW', label: 'Review' },
  { id: 'REJECTED', label: 'Rejected' },
  { id: 'APPROVED', label: 'Approved' },
  { id: 'PROCESSING', label: 'Active' },
];

export function DecisionInbox({
  runs,
  runDetailsById,
  filter,
  onFilterChange,
  searchQuery,
  onSearchChange,
  selectedRunId,
  onSelectRun,
  onCollapseInbox,
  loading,
  error,
  onRetry,
}: DecisionInboxProps) {
  const selectedRowRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    selectedRowRef.current?.scrollIntoView({ block: 'nearest' });
  }, [selectedRunId]);

  const counts: Record<InboxFilter, number> = {
    ALL: runs.length,
    NEEDS_REVIEW: runs.filter((r) => r.status === 'NEEDS_REVIEW').length,
    REJECTED: runs.filter((r) => r.status === 'REJECTED' || r.status === 'FAILED').length,
    APPROVED: runs.filter((r) => r.status === 'APPROVED').length,
    PROCESSING: runs.filter((r) => r.status === 'PROCESSING').length,
  };

  const query = searchQuery.trim().toLowerCase();
  const filteredRuns = runs.filter((r) => {
    if (filter === 'NEEDS_REVIEW' && r.status !== 'NEEDS_REVIEW') return false;
    if (filter === 'REJECTED' && r.status !== 'REJECTED' && r.status !== 'FAILED') return false;
    if (filter === 'APPROVED' && r.status !== 'APPROVED') return false;
    if (filter === 'PROCESSING' && r.status !== 'PROCESSING') return false;
    if (!query) return true;
    return [r.vendor_name, r.invoice_number, r.po_number, r.file_name]
      .filter(Boolean)
      .some((v) => String(v).toLowerCase().includes(query));
  });

  // Prioritize needs-review first when viewing "All"
  const sortedRuns =
    filter === 'ALL'
      ? [...filteredRuns].sort((a, b) => {
          const priority = (s: DecisionStatus) =>
            s === 'NEEDS_REVIEW' ? 0 : s === 'REJECTED' || s === 'FAILED' ? 1 : s === 'PROCESSING' ? 2 : 3;
          const diff = priority(a.status) - priority(b.status);
          return diff !== 0 ? diff : b.id - a.id;
        })
      : filteredRuns;

  return (
    <section className="inbox-panel" aria-label="Decision inbox">
      <div className="inbox-header">
        <div className="inbox-title-row">
          <h1 className="inbox-title">Decision inbox</h1>
          <button
            type="button"
            className="icon-btn"
            onClick={onCollapseInbox}
            aria-label="Collapse inbox panel"
            title="Collapse inbox for wider document view"
          >
            <PanelLeftClose size={16} strokeWidth={1.65} />
          </button>
        </div>

        <div className="search-box">
          <Search size={15} strokeWidth={1.65} />
          <input
            type="search"
            className="search-input"
            placeholder="Search vendor, invoice or PO…"
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            aria-label="Search invoices"
          />
        </div>

        <div className="inbox-tabs" role="tablist" aria-label="Decision status filter">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={filter === t.id}
              className={`tab-btn ${filter === t.id ? 'active' : ''}`}
              onClick={() => onFilterChange(t.id)}
            >
              <span>{t.label}</span>
              <span className="tab-count">{counts[t.id]}</span>
            </button>
          ))}
        </div>
      </div>

      <div
        className="inbox-list"
        role={!loading && !error && sortedRuns.length > 0 ? 'listbox' : undefined}
        aria-label="Invoices"
      >
        {loading ? (
          <div className="state-center">
            <p className="state-desc">Loading invoice decisions…</p>
          </div>
        ) : error ? (
          <div className="state-center">
            <AlertCircle size={20} strokeWidth={1.75} color="var(--color-rejected)" />
            <p className="state-title">Could not load inbox</p>
            <p className="state-desc">{error}</p>
            <button type="button" className="btn-secondary" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : sortedRuns.length === 0 ? (
          <div className="state-center">
            <Inbox size={20} strokeWidth={1.75} color="var(--color-text-muted)" />
            <p className="state-title">No invoices in this view</p>
            <p className="state-desc">
              {runs.length === 0
                ? 'Upload a vendor invoice PDF to start automated matching and validation.'
                : 'Try changing the status filter or clearing your search.'}
            </p>
          </div>
        ) : (
          sortedRuns.map((run) => {
            const detail = runDetailsById[run.id];
            const source = detail ?? run;
            const headline = derivePrimaryHeadline(source);
            const isSelected = run.id === selectedRunId;
            const statusCls = run.status.toLowerCase();

            return (
              <button
                key={run.id}
                ref={isSelected ? selectedRowRef : undefined}
                type="button"
                role="option"
                aria-selected={isSelected}
                className={`inbox-row ${isSelected ? 'selected' : ''}`}
                onClick={() => onSelectRun(run.id)}
              >
                <div className={`inbox-status-icon ${statusCls}`} aria-hidden="true">
                  <StatusIcon status={run.status} size={15} />
                </div>
                <div className="inbox-row-body">
                  <div className="inbox-row-reason">{headline}</div>
                  <div className="inbox-row-meta">
                    {run.vendor_name || 'Unknown vendor'} · {run.invoice_number || run.file_name}
                  </div>
                  <div className="inbox-row-footer">
                    <span className="inbox-row-amount">
                      {formatMoney(run.total_amount_cents, run.currency)}
                    </span>
                    <span>{formatRelativeTime(run.created_at)}</span>
                  </div>
                </div>
              </button>
            );
          })
        )}
      </div>
    </section>
  );
}
