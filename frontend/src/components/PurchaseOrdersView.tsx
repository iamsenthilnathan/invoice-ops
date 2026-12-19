import { useEffect, useState } from 'react';
import { AlertCircle, ArrowLeft, Info, ShoppingCart } from 'lucide-react';
import { api } from '../services/api';
import type { PurchaseOrderDetail, PurchaseOrderSummary, RunSummary } from '../types/api';
import { formatMoney } from '../utils/format';
import { StatusBadge } from './StatusBadge';

interface PurchaseOrdersViewProps {
  runs: RunSummary[];
  onSelectInvoice: (runId: number) => void;
}

export function PurchaseOrdersView({ runs, onSelectInvoice }: PurchaseOrdersViewProps) {
  const [pos, setPos] = useState<PurchaseOrderSummary[]>([]);
  const [selectedPoId, setSelectedPoId] = useState<number | null>(null);
  const [poDetail, setPoDetail] = useState<PurchaseOrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.listPurchaseOrders();
      setPos(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load purchase orders.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (selectedPoId === null) {
      setPoDetail(null);
      return;
    }
    api.getPurchaseOrder(selectedPoId).then(setPoDetail).catch(() => setPoDetail(null));
  }, [selectedPoId]);

  if (selectedPoId !== null && poDetail) {
    const associatedRuns = runs.filter((r) => r.po_number === poDetail.po_number);
    const pctUsed =
      poDetail.total_amount_cents > 0
        ? Math.min(100, (poDetail.invoiced_amount_cents / poDetail.total_amount_cents) * 100)
        : 0;

    return (
      <section className="page-panel" aria-label={`Purchase order ${poDetail.po_number}`}>
        <header className="page-header">
          <div>
            <button
              type="button"
              className="btn-secondary"
              style={{ height: 30, padding: '0 10px', fontSize: 12, marginBottom: 10, display: 'inline-flex', alignItems: 'center', gap: 5 }}
              onClick={() => setSelectedPoId(null)}
            >
              <ArrowLeft size={13} />
              All purchase orders
            </button>
            <h1 className="page-title">{poDetail.po_number}</h1>
            <p className="page-subtitle">
              {poDetail.vendor_name} · {poDetail.currency} · {poDetail.status.replace('_', ' ')}
            </p>
          </div>
        </header>

        <div className="page-scroll">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 24, maxWidth: 960 }}>
            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">Balance breakdown</h2>
                <span className="ev-section-meta">{Math.round(pctUsed)}% approved</span>
              </div>
              <div className="section-card-body">
                <div className="po-balance-bar" role="img" aria-label={`${Math.round(pctUsed)}% of purchase order value approved`}>
                  <div className="po-bar-approved" style={{ width: `${pctUsed}%` }} />
                </div>
                <div className="ledger-rows">
                  <div className="ledger-row">
                    <span className="ledger-label">Original PO value</span>
                    <span className="ledger-value">{formatMoney(poDetail.total_amount_cents, poDetail.currency)}</span>
                  </div>
                  <div className="ledger-row">
                    <span className="ledger-label">Approved invoice amount</span>
                    <span className="ledger-value">{formatMoney(poDetail.invoiced_amount_cents, poDetail.currency)}</span>
                  </div>
                  <div className="ledger-row total">
                    <span className="ledger-label">Remaining available balance</span>
                    <span className="ledger-value">{formatMoney(poDetail.remaining_balance_cents, poDetail.currency)}</span>
                  </div>
                </div>
                <p className="balance-status-note">
                  <Info size={12} style={{ verticalAlign: '-2px', marginRight: 4 }} />
                  Approved invoice amounts consume PO balance for control tracking and do not indicate payment has been executed.
                </p>
              </div>
            </div>

            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">Ordered line items</h2>
                <span className="ev-section-meta">{poDetail.line_items.length} items</span>
              </div>
              <div className="ops-table-wrap" style={{ border: 'none', borderRadius: 0 }}>
                <table className="ops-table">
                  <thead>
                    <tr>
                      <th scope="col">Description</th>
                      <th scope="col" style={{ textAlign: 'right' }}>Quantity</th>
                      <th scope="col" style={{ textAlign: 'right' }}>Unit price</th>
                      <th scope="col" style={{ textAlign: 'right' }}>Line total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {poDetail.line_items.map((li) => (
                      <tr key={li.id}>
                        <td>{li.description}</td>
                        <td className="num-col">{li.quantity}</td>
                        <td className="num-col">{formatMoney(li.unit_price_cents, poDetail.currency)}</td>
                        <td className="num-col" style={{ fontWeight: 500 }}>
                          {formatMoney(li.line_total_cents, poDetail.currency)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">Associated invoices</h2>
                <span className="ev-section-meta">{associatedRuns.length} linked</span>
              </div>
              {associatedRuns.length === 0 ? (
                <div className="section-card-body" style={{ color: 'var(--color-text-secondary)', fontSize: 13 }}>
                  No invoices have been matched against this purchase order yet.
                </div>
              ) : (
                <div className="ops-table-wrap" style={{ border: 'none', borderRadius: 0 }}>
                  <table className="ops-table">
                    <thead>
                      <tr>
                        <th scope="col">Invoice</th>
                        <th scope="col" style={{ textAlign: 'right' }}>Amount</th>
                        <th scope="col">Decision</th>
                        <th scope="col">Processed</th>
                      </tr>
                    </thead>
                    <tbody>
                      {associatedRuns.map((run) => (
                        <tr
                          key={run.id}
                          className="clickable"
                          tabIndex={0}
                          onClick={() => onSelectInvoice(run.id)}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault();
                              onSelectInvoice(run.id);
                            }
                          }}
                        >
                          <td style={{ fontWeight: 500 }} className="tabular">
                            {run.invoice_number || run.file_name}
                          </td>
                          <td className="num-col">{formatMoney(run.total_amount_cents, run.currency)}</td>
                          <td>
                            <StatusBadge status={run.status} />
                          </td>
                          <td className="tabular" style={{ color: 'var(--color-text-secondary)' }}>
                            {new Date(run.created_at).toLocaleDateString('en-US', {
                              month: 'short',
                              day: 'numeric',
                              year: 'numeric',
                            })}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="page-panel" aria-label="Purchase orders">
      <header className="page-header">
        <div>
          <h1 className="page-title">Purchase orders</h1>
          <p className="page-subtitle">Read-only ledger of authorized purchase orders and remaining balances.</p>
        </div>
      </header>

      <div className="page-scroll">
        {loading ? (
          <div className="state-center">
            <p className="state-desc">Loading purchase orders…</p>
          </div>
        ) : error ? (
          <div className="state-center">
            <AlertCircle size={22} color="var(--color-rejected)" />
            <p className="state-title">Could not load purchase orders</p>
            <p className="state-desc">{error}</p>
            <button type="button" className="btn-secondary" onClick={load}>
              Retry
            </button>
          </div>
        ) : pos.length === 0 ? (
          <div className="state-center">
            <ShoppingCart size={22} color="var(--color-text-muted)" />
            <p className="state-title">No purchase orders available</p>
          </div>
        ) : (
          <div className="ops-table-wrap">
            <table className="ops-table">
              <thead>
                <tr>
                  <th scope="col">PO reference</th>
                  <th scope="col">Vendor</th>
                  <th scope="col" style={{ textAlign: 'right' }}>Original value</th>
                  <th scope="col" style={{ textAlign: 'right' }}>Approved</th>
                  <th scope="col" style={{ textAlign: 'right' }}>Remaining</th>
                  <th scope="col" style={{ width: 150 }}>Utilization</th>
                  <th scope="col">Status</th>
                </tr>
              </thead>
              <tbody>
                {pos.map((po) => {
                  const pct =
                    po.total_amount_cents > 0
                      ? Math.min(100, (po.invoiced_amount_cents / po.total_amount_cents) * 100)
                      : 0;
                  return (
                    <tr
                      key={po.id}
                      className="clickable"
                      tabIndex={0}
                      onClick={() => setSelectedPoId(po.id)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSelectedPoId(po.id);
                        }
                      }}
                    >
                      <td style={{ fontWeight: 600 }} className="tabular">{po.po_number}</td>
                      <td>{po.vendor_name}</td>
                      <td className="num-col">{formatMoney(po.total_amount_cents, po.currency)}</td>
                      <td className="num-col">{formatMoney(po.invoiced_amount_cents, po.currency)}</td>
                      <td className="num-col" style={{ fontWeight: 500 }}>
                        {formatMoney(po.remaining_balance_cents, po.currency)}
                      </td>
                      <td>
                        <div className="po-balance-bar" style={{ margin: 0, height: 6 }} role="img" aria-label={`${Math.round(pct)}% approved`}>
                          <div className="po-bar-approved" style={{ width: `${pct}%` }} />
                        </div>
                      </td>
                      <td style={{ color: 'var(--color-text-secondary)', fontSize: 12.5 }}>
                        {po.status.replace('_', ' ')}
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
