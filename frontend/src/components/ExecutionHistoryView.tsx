import { useEffect, useState } from 'react';
import { Activity, ChevronDown, ChevronRight } from 'lucide-react';
import { api } from '../services/api';
import type { RunDetail, RunSummary } from '../types/api';
import {
  collapseStageEvents,
  describeExtractionMethod,
  formatDuration,
  formatShortTime,
  formatStatusLabel,
} from '../utils/format';
import { StatusBadge } from './StatusBadge';

interface ExecutionHistoryViewProps {
  runs: RunSummary[];
  onOpenWorkspace: (runId: number) => void;
}

export function ExecutionHistoryView({ runs, onOpenWorkspace }: ExecutionHistoryViewProps) {
  const [selectedId, setSelectedId] = useState<number | null>(runs[0]?.id ?? null);
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [techOpen, setTechOpen] = useState(false);

  useEffect(() => {
    if (selectedId === null) {
      setDetail(null);
      return;
    }
    setTechOpen(false);
    api.getRun(selectedId).then(setDetail).catch(() => setDetail(null));
  }, [selectedId]);

  return (
    <section className="page-panel" aria-label="Execution history">
      <header className="page-header">
        <div>
          <h1 className="page-title">Execution history</h1>
          <p className="page-subtitle">
            Chronological log of processing runs. Business rejections are distinct from technical failures.
          </p>
        </div>
      </header>

      <div className="page-scroll">
        {runs.length === 0 ? (
          <div className="state-center">
            <Activity size={22} color="var(--color-text-muted)" />
            <p className="state-title">No processing runs yet</p>
            <p className="state-desc">Upload an invoice PDF to record its execution timeline.</p>
          </div>
        ) : (
          <div className="overview-grid" style={{ gridTemplateColumns: '1.15fr 1fr' }}>
            <div className="ops-table-wrap">
              <table className="ops-table">
                <thead>
                  <tr>
                    <th scope="col">Invoice / File</th>
                    <th scope="col">Outcome</th>
                    <th scope="col">Started</th>
                    <th scope="col" style={{ textAlign: 'right' }}>Duration</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run) => {
                    const isSelected = run.id === selectedId;
                    const processingState =
                      run.status === 'FAILED'
                        ? 'Technical failure'
                        : run.status === 'PROCESSING'
                          ? 'In progress'
                          : 'Completed';
                    return (
                      <tr
                        key={run.id}
                        className={`clickable ${isSelected ? 'selected' : ''}`}
                        tabIndex={0}
                        onClick={() => setSelectedId(run.id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            setSelectedId(run.id);
                          }
                        }}
                      >
                        <td>
                          <div style={{ fontWeight: 500 }} className="tabular">
                            {run.invoice_number || run.file_name}
                          </div>
                          <div style={{ fontSize: 12, color: 'var(--color-text-secondary)' }}>
                            {processingState} · Run #{run.id}
                          </div>
                        </td>
                        <td>
                          <StatusBadge status={run.status} />
                        </td>
                        <td className="tabular" style={{ color: 'var(--color-text-secondary)', whiteSpace: 'nowrap' }}>
                          {formatShortTime(run.created_at)}
                        </td>
                        <td className="num-col">{formatDuration(run.duration_ms)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            <div className="section-card">
              <div className="section-card-header">
                <h2 className="section-card-title">
                  {detail ? `Run #${detail.id} timeline` : 'Select a run'}
                </h2>
                {detail && detail.status !== 'FAILED' && (
                  <button
                    type="button"
                    className="btn-secondary"
                    style={{ height: 30, padding: '0 10px', fontSize: 12 }}
                    onClick={() => onOpenWorkspace(detail.id)}
                  >
                    Inspect decision
                  </button>
                )}
              </div>

              {detail ? (
                <div className="section-card-body">
                  {detail.status === 'FAILED' && (
                    <div className="inline-error-banner" style={{ marginBottom: 14 }}>
                      <span>
                        <strong>Technical failure:</strong>{' '}
                        {detail.error_message || 'Unexpected processing error.'}
                      </span>
                    </div>
                  )}

                  <p style={{ margin: '0 0 14px', fontSize: 12.5, color: 'var(--color-text-secondary)' }}>
                    {describeExtractionMethod(detail.extraction_method).summary}
                  </p>

                  <div className="timeline">
                    {collapseStageEvents(detail.events).map((ev) => (
                      <div className="timeline-item" key={ev.label}>
                        <span className={`timeline-dot ${ev.status.toLowerCase()}`} aria-hidden="true" />
                        <div className="timeline-body">
                          <div className="timeline-top">
                            <span className="timeline-stage">{ev.label}</span>
                            <span className="timeline-meta">
                              {ev.status === 'FAILED' ? 'Failed · ' : ''}
                              {ev.duration_ms !== null ? `${formatDuration(ev.duration_ms)} · ` : ''}
                              {formatShortTime(ev.created_at)}
                            </span>
                          </div>
                          {ev.message && <div className="timeline-msg">{ev.message}</div>}
                        </div>
                      </div>
                    ))}
                  </div>

                  <div style={{ marginTop: 18, paddingTop: 14, borderTop: '1px solid var(--color-border)' }}>
                    <button
                      type="button"
                      className="disclosure-trigger"
                      aria-expanded={techOpen}
                      onClick={() => setTechOpen((o) => !o)}
                    >
                      <span className="disclosure-left">
                        {techOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                        <span style={{ fontSize: 12.5, fontWeight: 500, color: 'var(--color-text-secondary)' }}>
                          Technical extraction details
                        </span>
                      </span>
                    </button>

                    {techOpen && (
                      <div className="check-details" style={{ paddingLeft: 20, marginTop: 8 }}>
                        <div>Method: <span className="tech-code">{detail.extraction_method || '—'}</span></div>
                        <div>Outcome: <span className="tech-code">{formatStatusLabel(detail.status)}</span></div>
                        <div>File hash: <span className="tech-code">{detail.file_hash}</span></div>
                        <div>Confidence: <span className="tech-code">{detail.extraction_confidence || '—'}</span></div>
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="section-card-body" style={{ color: 'var(--color-text-secondary)', fontSize: 13 }}>
                  Select any execution run from the table to inspect its step-by-step timeline.
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
