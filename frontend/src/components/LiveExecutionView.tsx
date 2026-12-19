import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Loader2,
  XCircle,
} from 'lucide-react';
import { api } from '../services/api';
import type { RunDetail, StageEvent } from '../types/api';
import {
  formatDuration,
  formatFriendlyStage,
  formatShortTime,
  formatStatusLabel,
} from '../utils/format';

const ORDERED_STAGES = [
  'Received',
  'Reading document',
  'Extracting information',
  'Verifying extracted data',
  'Matching purchase order',
  'Checking duplicates',
  'Applying business rules',
  'Recording decision',
];

interface LiveExecutionViewProps {
  runId: number;
  onComplete: (run: RunDetail) => void;
  onBack: () => void;
}

export function LiveExecutionView({ runId, onComplete, onBack }: LiveExecutionViewProps) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [events, setEvents] = useState<StageEvent[]>([]);
  const [networkWarning, setNetworkWarning] = useState<string | null>(null);
  const [expandedStage, setExpandedStage] = useState<string | null>(null);
  const [announcedStatus, setAnnouncedStatus] = useState('');

  useEffect(() => {
    let active = true;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const [detail, evs] = await Promise.all([api.getRun(runId), api.getRunEvents(runId)]);
        if (!active) return;
        setRun(detail);
        setEvents(evs);
        setNetworkWarning(null);

        if (detail.status === 'PROCESSING') {
          timer = window.setTimeout(poll, 750);
        } else {
          setAnnouncedStatus(`Processing finished with status: ${formatStatusLabel(detail.status)}.`);
        }
      } catch (err) {
        if (!active) return;
        setNetworkWarning(
          err instanceof Error
            ? `Connection interrupted (${err.message}). The server may still be processing your invoice — retrying automatically.`
            : 'Connection interrupted. The server may still be processing your invoice — retrying automatically.',
        );
        timer = window.setTimeout(poll, 2000);
      }
    };

    poll();
    return () => {
      active = false;
      if (timer) window.clearTimeout(timer);
    };
  }, [runId]);

  // Index latest event per stage
  const stageMap = new Map<string, StageEvent>();
  for (const ev of events) {
    const prev = stageMap.get(ev.stage);
    if (!prev || ev.status === 'COMPLETED' || ev.status === 'FAILED' || ev.id > prev.id) {
      stageMap.set(ev.stage, ev);
    }
  }

  const isFailed = run?.status === 'FAILED';
  const isDone = run && run.status !== 'PROCESSING';

  return (
    <section className="page-panel" aria-label="Invoice processing status">
      <div className="sr-only" aria-live="polite">
        {announcedStatus}
      </div>

      <header className="page-header">
        <div>
          <button
            type="button"
            className="btn-secondary"
            style={{ height: 30, padding: '0 10px', fontSize: 12, marginBottom: 10, display: 'inline-flex', alignItems: 'center', gap: 5 }}
            onClick={onBack}
          >
            <ArrowLeft size={13} strokeWidth={1.75} />
            Back to inbox
          </button>
          <h1 className="page-title">
            {isFailed
              ? 'Processing failed'
              : isDone
                ? `Decision recorded: ${formatStatusLabel(run.status)}`
                : 'Processing your invoice'}
          </h1>
          <p className="page-subtitle">
            {run ? `${run.file_name} · Run #${run.id}` : `Run #${runId}`}
            {run?.duration_ms !== null && run?.duration_ms !== undefined
              ? ` · Completed in ${formatDuration(run.duration_ms)}`
              : ''}
          </p>
        </div>

        {run && isDone && !isFailed && (
          <button type="button" className="btn-primary" onClick={() => onComplete(run)}>
            Open decision workspace
            <ArrowRight size={15} strokeWidth={1.85} />
          </button>
        )}
      </header>

      <div className="page-scroll">
        <div className="execution-shell">
          {networkWarning && (
            <div className="inline-warn-banner" role="status">
              <AlertTriangle size={16} strokeWidth={1.85} style={{ flexShrink: 0, marginTop: 1 }} />
              <span>{networkWarning}</span>
            </div>
          )}

          {isFailed && (
            <div className="inline-error-banner" role="alert">
              <XCircle size={16} strokeWidth={1.85} style={{ flexShrink: 0, marginTop: 1 }} />
              <div>
                <strong>Technical processing failure</strong> (not a business rejection).{' '}
                {run?.error_message || 'An unexpected error occurred while reading or validating this file.'}
              </div>
            </div>
          )}

          <div className="section-card">
            <div className="section-card-header">
              <h2 className="section-card-title">Execution steps</h2>
              <span className="ev-section-meta">
                {events.filter((e) => e.status === 'COMPLETED').length} of {ORDERED_STAGES.length} completed
              </span>
            </div>
            <div className="section-card-body">
              {ORDERED_STAGES.map((stage) => {
                const ev = stageMap.get(stage);
                let state: 'completed' | 'active' | 'failed' | 'pending' = 'pending';
                if (ev?.status === 'FAILED') state = 'failed';
                else if (ev?.status === 'COMPLETED') state = 'completed';
                else if (ev?.status === 'STARTED' || run?.current_stage === stage) state = 'active';

                const isOpen = expandedStage === stage;
                const canExpand = Boolean(ev?.message);

                return (
                  <div className="exec-stage-row" key={stage}>
                    <div className={`exec-stage-icon ${state}`} aria-hidden="true">
                      {state === 'completed' && <CheckCircle2 size={14} strokeWidth={2} />}
                      {state === 'active' && <Loader2 size={14} strokeWidth={2} />}
                      {state === 'failed' && <XCircle size={14} strokeWidth={2} />}
                      {state === 'pending' && <Clock size={13} strokeWidth={1.75} />}
                    </div>

                    <div style={{ flex: 1, minWidth: 0 }}>
                      <button
                        type="button"
                        disabled={!canExpand}
                        aria-expanded={canExpand ? isOpen : undefined}
                        onClick={() => canExpand && setExpandedStage(isOpen ? null : stage)}
                        style={{
                          width: '100%',
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          gap: 12,
                          border: 'none',
                          background: 'transparent',
                          padding: 0,
                          textAlign: 'left',
                          cursor: canExpand ? 'pointer' : 'default',
                        }}
                      >
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                          <span
                            style={{
                              fontSize: 13.5,
                              fontWeight: state === 'pending' ? 400 : 500,
                              color:
                                state === 'pending'
                                  ? 'var(--color-text-muted)'
                                  : 'var(--color-text-primary)',
                            }}
                          >
                            {formatFriendlyStage(stage)}
                          </span>
                          {canExpand &&
                            (isOpen ? (
                              <ChevronDown size={14} color="var(--color-text-muted)" />
                            ) : (
                              <ChevronRight size={14} color="var(--color-text-muted)" />
                            ))}
                        </span>

                        <span className="timeline-meta">
                          {ev ? (
                            <>
                              {ev.status === 'COMPLETED'
                                ? 'Done'
                                : ev.status === 'FAILED'
                                  ? 'Failed'
                                  : 'In progress'}
                              {ev.duration_ms !== null ? ` · ${formatDuration(ev.duration_ms)}` : ''}
                              {` · ${formatShortTime(ev.created_at)}`}
                            </>
                          ) : (
                            'Pending'
                          )}
                        </span>
                      </button>

                      {isOpen && ev?.message && (
                        <div
                          style={{
                            marginTop: 6,
                            fontSize: 12.5,
                            color: 'var(--color-text-secondary)',
                            background: 'var(--color-surface-subtle)',
                            padding: '8px 10px',
                            borderRadius: 6,
                          }}
                        >
                          {ev.message}
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
