import type { DecisionStatus, RunDetail, RunSummary } from '../types/api';

export const HUMAN_RULE_LABELS: Record<string, string> = {
  ARITHMETIC_CONSISTENCY: "Invoice totals don't add up",
  LINE_ITEM_MATCHING: 'Quantity and pricing discrepancies',
  DUPLICATE_INVOICE_NUMBER_CHECK: 'Possible duplicate invoice',
  CRITICAL_FIELDS_EXTRACTION: 'Required information missing',
  CURRENCY_MATCH: 'Currency mismatch',
  PO_REMAINING_BALANCE: 'Invoice exceeds available balance',
  DUPLICATE_FILE_CHECK: 'Invoice already processed',
  PO_EXISTENCE_AND_STATUS: 'Purchase order unavailable',
  VENDOR_MATCH: 'Vendor mismatch',
  VENDOR_ACTIVE_STATUS: 'Vendor is inactive',
  POSITIVE_TOTAL_AMOUNT: 'Invalid invoice amount',
};

export const HUMAN_PASS_LABELS: Record<string, string> = {
  ARITHMETIC_CONSISTENCY: 'Invoice totals are consistent',
  LINE_ITEM_MATCHING: 'Line items match purchase order',
  DUPLICATE_INVOICE_NUMBER_CHECK: 'No duplicate invoice number found',
  CRITICAL_FIELDS_EXTRACTION: 'All required fields extracted',
  CURRENCY_MATCH: 'Currency matches purchase order',
  PO_REMAINING_BALANCE: 'Within available purchase order balance',
  DUPLICATE_FILE_CHECK: 'Unique file (not previously processed)',
  PO_EXISTENCE_AND_STATUS: 'Purchase order active and matched',
  VENDOR_MATCH: 'Vendor matches purchase order',
  VENDOR_ACTIVE_STATUS: 'Vendor is active',
  POSITIVE_TOTAL_AMOUNT: 'Invoice amount is valid',
};

export const FRIENDLY_STAGE_LABELS: Record<string, string> = {
  Received: 'Invoice received',
  'Reading document': 'Reading your invoice',
  'Extracting information': 'Identifying invoice details',
  'Verifying extracted data': 'Verifying extracted information',
  'Matching purchase order': 'Finding the purchase order',
  'Checking duplicates': 'Checking for duplicates',
  'Applying business rules': 'Checking against purchase requirements',
  VALIDATION: 'Checking against purchase requirements',
  'Recording decision': 'Recording the decision',
};

export interface ConsolidatedStage {
  stage: string;
  label: string;
  status: 'COMPLETED' | 'FAILED' | 'STARTED';
  message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export function collapseStageEvents(
  events: { id: number; stage: string; status: 'STARTED' | 'COMPLETED' | 'FAILED'; message: string | null; duration_ms: number | null; created_at: string }[],
): ConsolidatedStage[] {
  const byKey = new Map<string, ConsolidatedStage>();
  const order: string[] = [];
  for (const ev of events) {
    const label = formatFriendlyStage(ev.stage);
    const existing = byKey.get(label);
    if (!existing) {
      order.push(label);
      byKey.set(label, {
        stage: ev.stage,
        label,
        status: ev.status,
        message: ev.message,
        duration_ms: ev.duration_ms,
        created_at: ev.created_at,
      });
    } else if (ev.status === 'COMPLETED' || ev.status === 'FAILED' || existing.status === 'STARTED') {
      byKey.set(label, {
        stage: ev.stage,
        label,
        status: ev.status,
        message: ev.message ?? existing.message,
        duration_ms: ev.duration_ms ?? existing.duration_ms,
        created_at: ev.created_at,
      });
    }
  }
  return order.map((k) => byKey.get(k)!);
}

export function describeExtractionMethod(method: string | null | undefined): {
  usedAi: boolean;
  summary: string;
} {
  if (!method) return { usedAi: false, summary: 'Standard document reading' };
  const upper = method.toUpperCase();
  if (upper.includes('HYBRID') || upper.includes('LLM')) {
    return {
      usedAi: true,
      summary: 'Additional document interpretation was required.',
    };
  }
  if (upper.includes('MIXED')) {
    return {
      usedAi: false,
      summary: 'Standard reading with scanned-page recognition (no AI assistance needed).',
    };
  }
  if (upper.includes('OCR')) {
    return {
      usedAi: false,
      summary: 'Scanned-page text recognition (no AI assistance needed).',
    };
  }
  return {
    usedAi: false,
    summary: 'Processed directly from digital PDF text (no AI assistance needed).',
  };
}

export function formatFriendlyStage(stage: string): string {
  return FRIENDLY_STAGE_LABELS[stage] ?? stage;
}

export function formatHumanMoneyInText(text: string): string {
  return text.replace(/\$(\d+(?:\.\d{2})?)/g, (_m, numStr) => {
    const n = Number(numStr);
    if (!Number.isFinite(n)) return `$${numStr}`;
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(n);
  });
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return '—';
  if (ms < 1000) return `${ms} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatPassRuleName(rule: string): string {
  return HUMAN_PASS_LABELS[rule] ?? formatRuleName(rule);
}

export function formatMoney(cents: number | null | undefined, currency?: string | null): string {
  if (cents === null || cents === undefined) return '—';
  const cur = (currency || 'USD').toUpperCase();
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: cur,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(cents / 100);
  } catch {
    return `${cur} ${(cents / 100).toFixed(2)}`;
  }
}

export function formatRelativeTime(iso: string): string {
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return iso;
  const diffSec = Math.floor((Date.now() - then) / 1000);
  if (diffSec < 10) return 'just now';
  if (diffSec < 60) return `${diffSec}s ago`;
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin}m ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}h ago`;
  const diffDay = Math.floor(diffHr / 24);
  if (diffDay < 30) return `${diffDay}d ago`;
  return new Date(iso).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

export function formatShortTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function formatStatusLabel(status: DecisionStatus): string {
  switch (status) {
    case 'APPROVED':
      return 'Approved';
    case 'NEEDS_REVIEW':
      return 'Needs review';
    case 'REJECTED':
      return 'Rejected';
    case 'PROCESSING':
      return 'Processing';
    case 'FAILED':
      return 'Failed';
  }
}

export function formatRuleName(rule: string): string {
  if (HUMAN_RULE_LABELS[rule]) return HUMAN_RULE_LABELS[rule];
  const acronyms: Record<string, string> = { po: 'PO', id: 'ID', pdf: 'PDF', ocr: 'OCR' };
  return rule
    .toLowerCase()
    .split('_')
    .map((part) => acronyms[part] ?? part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

export function derivePrimaryHeadline(run: RunSummary | RunDetail): string {
  if ('validation_results' in run && run.validation_results.length > 0) {
    const failed = run.validation_results.find((v) => v.outcome === 'FAIL');
    if (failed) return formatRuleName(failed.rule_evaluated);
    const warned = run.validation_results.find((v) => v.outcome === 'WARN');
    if (warned) return formatRuleName(warned.rule_evaluated);
  }
  switch (run.status) {
    case 'APPROVED':
      return 'Passed all required checks';
    case 'NEEDS_REVIEW':
      return 'Review required';
    case 'REJECTED':
      return 'Rejected by policy';
    case 'FAILED':
      return 'Processing failed';
    case 'PROCESSING':
      return run.current_stage || 'Processing';
  }
}
