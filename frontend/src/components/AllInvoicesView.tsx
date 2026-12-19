import { useMemo } from 'react';
import { AlertCircle, ArrowUpDown, FileText, Search } from 'lucide-react';
import type { RunDetail, RunSummary } from '../types/api';
import { derivePrimaryHeadline, formatMoney } from '../utils/format';
import { StatusBadge } from './StatusBadge';

export type SortKey = 'created_at' | 'total_amount_cents' | 'vendor_name' | 'status';

interface AllInvoicesViewProps {
  runs: RunSummary[];
  runDetailsById: Record<number, RunDetail>;
  loading: boolean;
  error: string | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  statusFilter: string;
  onStatusFilterChange: (s: string) => void;
  sortKey: SortKey;
  sortAsc: boolean;
  onSort: (key: SortKey) => void;
  onSelectRun: (runId: number) => void;
  onRetry: () => void;
}

export function AllInvoicesView({
  runs,
  runDetailsById,
  loading,
  error,
  searchQuery,
  onSearchChange,
  statusFilter,
  onStatusFilterChange,
  sortKey,
  sortAsc,
  onSort,
  onSelectRun,
  onRetry,
}: AllInvoicesViewProps) {
  const filtered = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const list = runs.filter((r) => {
      if (statusFilter !== 'ALL' && r.status !== statusFilter) return false;
      if (!q) return true;
      return [r.invoice_number, r.vendor_name, r.po_number, r.file_name]
        .filter(Boolean)
        .some((v) => String(v).toLowerCase().includes(q));
    });

    return [...list].sort((a, b) => {
      let cmp = 0;
      if (sortKey === 'total_amount_cents') {
        cmp = (a.total_amount_cents ?? 0) - (b.total_amount_cents ?? 0);
      } else if (sortKey === 'vendor_name') {
        cmp = (a.vendor_name || '').localeCompare(b.vendor_name || '');
      } else if (sortKey === 'status') {
        cmp = a.status.localeCompare(b.status);
      } else {
        cmp = new Date(a.created_at).getTime() - new Date(b.created_at).getTime();
      }
      return sortAsc ? cmp : -cmp;
    });
  }, [runs, searchQuery, statusFilter, sortKey, sortAsc]);

  const hasFilters = Boolean(searchQuery.trim()) || statusFilter !== 'ALL';

  return (
    <section className="page-panel" aria-label="All invoices">
      <header className="page-header">
        <div>
          <h1 className="page-title">All invoices</h1>
          <p className="page-subtitle">
            {runs.length} total {runs.length === 1 ? 'record' : 'records'} persisted in the workspace.
          </p>
        </div>
      </header>

      <div className="page-scroll">
        <div className="toolbar-row">
          <div className="toolbar-left">
            <div className="search-box" style={{ margin: 0, width: 280 }}>
              <Search size={15} strokeWidth={1.65} />
              <input
                type="search"
                className="search-input"
                placeholder="Search invoice, vendor or PO…"
                value={searchQuery}
                onChange={(e) => onSearchChange(e.target.value)}
                aria-label="Search all invoices"
              />
            </div>

            <select
              className="select-control"
              aria-label="Filter invoices by status"
              value={statusFilter}
              onChange={(e) => onStatusFilterChange(e.target.value)}
            >
              <option value="ALL">All decisions</option>
              <option value="NEEDS_REVIEW">Needs review</option>
              <option value="REJECTED">Rejected</option>
              <option value="APPROVED">Approved</option>
              <option value="PROCESSING">Processing</option>
              <option value="FAILED">Failed</option>
            </select>

            {hasFilters && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  onSearchChange('');
                  onStatusFilterChange('ALL');
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        </div>

        {loading ? (
          <div className="state-center">
            <p className="state-desc">Loading invoices…</p>
          </div>
        ) : error ? (
          <div className="state-center">
            <AlertCircle size={22} color="var(--color-rejected)" />
            <p className="state-title">Unable to retrieve invoices</p>
            <p className="state-desc">{error}</p>
            <button type="button" className="btn-secondary" onClick={onRetry}>
              Retry
            </button>
          </div>
        ) : filtered.length === 0 ? (
          <div className="state-center">
            <FileText size={22} color="var(--color-text-muted)" />
            <p className="state-title">
              {runs.length === 0
                ? 'No invoices uploaded yet'
                : statusFilter === 'NEEDS_REVIEW' && !searchQuery.trim()
                  ? 'No invoices requiring review'
                  : 'No matching invoices'}
            </p>
            <p className="state-desc">
              {runs.length === 0
                ? 'Use the Upload invoice button to process your first vendor PDF.'
                : 'Adjust your search or clear active filters to view all records.'}
            </p>
            {hasFilters && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => {
                  onSearchChange('');
                  onStatusFilterChange('ALL');
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        ) : (
          <div className="ops-table-wrap">
            <table className="ops-table">
              <thead>
                <tr>
                  <th scope="col">Invoice</th>
                  <th scope="col">
                    <button type="button" className="sort-btn" onClick={() => onSort('vendor_name')}>
                      Vendor <ArrowUpDown size={12} />
                    </button>
                  </th>
                  <th scope="col">PO reference</th>
                  <th scope="col" style={{ textAlign: 'right' }}>
                    <button type="button" className="sort-btn" onClick={() => onSort('total_amount_cents')}>
                      Amount <ArrowUpDown size={12} />
                    </button>
                  </th>
                  <th scope="col">
                    <button type="button" className="sort-btn" onClick={() => onSort('status')}>
                      Decision <ArrowUpDown size={12} />
                    </button>
                  </th>
                  <th scope="col">Primary reason</th>
                  <th scope="col">
                    <button type="button" className="sort-btn" onClick={() => onSort('created_at')}>
                      Processed <ArrowUpDown size={12} />
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((run) => {
                  const detail = runDetailsById[run.id];
                  const reason = derivePrimaryHeadline(detail ?? run);
                  return (
                    <tr
                      key={run.id}
                      className="clickable"
                      tabIndex={0}
                      onClick={() => onSelectRun(run.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          onSelectRun(run.id);
                        }
                      }}
                    >
                      <td style={{ fontWeight: 500 }} className="tabular">
                        {run.invoice_number || run.file_name}
                      </td>
                      <td>{run.vendor_name || 'Unknown vendor'}</td>
                      <td className="tabular" style={{ color: 'var(--color-text-secondary)' }}>
                        {run.po_number || '—'}
                      </td>
                      <td className="num-col" style={{ fontWeight: 500 }}>
                        {formatMoney(run.total_amount_cents, run.currency)}
                      </td>
                      <td>
                        <StatusBadge status={run.status} />
                      </td>
                      <td style={{ color: 'var(--color-text-secondary)', maxWidth: 260 }}>
                        {reason}
                      </td>
                      <td className="tabular" style={{ color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>
                        {new Date(run.created_at).toLocaleDateString('en-US', {
                          month: 'short',
                          day: 'numeric',
                          year: 'numeric',
                        })}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
