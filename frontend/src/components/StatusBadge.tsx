import { AlertTriangle, CheckCircle2, Loader2, XCircle } from 'lucide-react';
import type { DecisionStatus } from '../types/api';
import { formatStatusLabel } from '../utils/format';

export function StatusIcon({ status, size = 15 }: { status: DecisionStatus; size?: number }) {
  switch (status) {
    case 'APPROVED':
      return <CheckCircle2 size={size} strokeWidth={2} />;
    case 'NEEDS_REVIEW':
      return <AlertTriangle size={size} strokeWidth={2} />;
    case 'REJECTED':
    case 'FAILED':
      return <XCircle size={size} strokeWidth={2} />;
    case 'PROCESSING':
      return <Loader2 size={size} strokeWidth={2} />;
  }
}

export function StatusBadge({ status }: { status: DecisionStatus }) {
  const cls = status.toLowerCase();
  return (
    <span className={`status-badge ${cls}`} role="status">
      <StatusIcon status={status} size={13} />
      {formatStatusLabel(status)}
    </span>
  );
}
