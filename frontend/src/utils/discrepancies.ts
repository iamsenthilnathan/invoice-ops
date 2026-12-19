import type { ValidationOutcome } from '../types/api';
import { formatRuleName } from './format';

export interface StructuredDiscrepancy {
  id: string;
  title: string;
  summary?: string;
  context?: string;
  severity: 'warn' | 'fail';
  expectedLabel?: string;
  expectedValue?: string;
  observedLabel?: string;
  observedValue?: string;
  diffLabel?: string;
  diffValue?: string;
  description?: string;
  nextStep?: string;
  compareRatio?: { expectedPct: number; observedPct: number };
  ruleCode: string;
}

function parseMoney(raw: string): number | null {
  const num = Number(raw.replace(/[$,€£₹,\s]/g, ''));
  return Number.isFinite(num) ? num : null;
}

function formatPercentDiff(expected: number, observed: number): string | null {
  if (!Number.isFinite(expected) || !Number.isFinite(observed) || expected === 0) {
    return null;
  }
  const pct = ((observed - expected) / expected) * 100;
  const rounded = Math.round(pct * 100) / 100;
  const sign = rounded > 0 ? '+' : rounded < 0 ? '−' : '';
  return `${sign}${Math.abs(rounded)}%`;
}

function makeRatio(expected: number, observed: number): { expectedPct: number; observedPct: number } | undefined {
  const maxVal = Math.max(expected, observed);
  if (!Number.isFinite(maxVal) || maxVal <= 0) return undefined;
  return {
    expectedPct: Math.max(4, Math.min(100, (expected / maxVal) * 100)),
    observedPct: Math.max(4, Math.min(100, (observed / maxVal) * 100)),
  };
}

/**
 * Parse real backend validation outcomes into deterministic, plain-language,
 * evidence-grounded discrepancy cards. Never invokes an LLM or invents facts.
 */
export function buildStructuredDiscrepancies(
  validationResults: ValidationOutcome[],
): StructuredDiscrepancy[] {
  const out: StructuredDiscrepancy[] = [];
  const exceptions = validationResults.filter((v) => v.outcome === 'FAIL' || v.outcome === 'WARN');

  for (const check of exceptions) {
    const severity = check.outcome === 'FAIL' ? 'fail' : 'warn';

    if (check.rule_evaluated === 'LINE_ITEM_MATCHING') {
      const stripped = check.reason.replace(/^Line-item validation issues:\s*/i, '');
      const segments = stripped.split(/;\s*/).filter(Boolean);
      for (let i = 0; i < segments.length; i++) {
        const seg = segments[i];
        const mQty = seg.match(/'([^']+)':\s*quantity\s+([\d.]+)\s+exceeds\s+PO\s+quantity\s+([\d.]+)/i);
        if (mQty) {
          const [, itemName, invQtyRaw, poQtyRaw] = mQty;
          const invQty = Number(invQtyRaw);
          const poQty = Number(poQtyRaw);
          const delta = invQty - poQty;
          const pct = formatPercentDiff(poQty, invQty);
          out.push({
            id: `${check.rule_evaluated}-qty-${i}`,
            title: 'Quantity exceeds purchase order',
            summary: `The supplier billed for ${delta} additional ${delta === 1 ? 'unit' : 'units'}.`,
            context: itemName,
            severity,
            expectedLabel: 'Ordered',
            expectedValue: `${poQtyRaw} units`,
            observedLabel: 'Invoiced',
            observedValue: `${invQtyRaw} units`,
            diffLabel: 'Difference',
            diffValue: pct ? `${delta > 0 ? '+' : ''}${delta} (${pct})` : `${delta > 0 ? '+' : ''}${delta} units`,
            nextStep: 'Confirm whether the additional units were authorized before proceeding.',
            compareRatio: makeRatio(poQty, invQty),
            ruleCode: check.rule_evaluated,
          });
          continue;
        }

        const mPrice = seg.match(/'([^']+)':\s*unit price\s+([$€£₹]?[\d,.]+)\s+differs from PO price\s+([$€£₹]?[\d,.]+)/i);
        if (mPrice) {
          const [, itemName, invPriceRaw, poPriceRaw] = mPrice;
          const invPrice = parseMoney(invPriceRaw);
          const poPrice = parseMoney(poPriceRaw);
          const pct = invPrice !== null && poPrice !== null ? formatPercentDiff(poPrice, invPrice) : null;
          const summary =
            invPrice !== null && poPrice !== null
              ? invPrice < poPrice
                ? `The unit price is lower than the agreed purchase order rate.`
                : `The unit price is higher than the agreed purchase order rate.`
              : undefined;
          out.push({
            id: `${check.rule_evaluated}-price-${i}`,
            title: 'Unit price differs from purchase order',
            summary,
            context: itemName,
            severity,
            expectedLabel: 'Agreed PO rate',
            expectedValue: poPriceRaw,
            observedLabel: 'Invoiced rate',
            observedValue: invPriceRaw,
            diffLabel: 'Difference',
            diffValue: pct ?? 'Unavailable',
            nextStep: 'Verify whether the revised unit price reflects an agreed contract change or credit.',
            compareRatio: invPrice !== null && poPrice !== null ? makeRatio(poPrice, invPrice) : undefined,
            ruleCode: check.rule_evaluated,
          });
          continue;
        }

        out.push({
          id: `${check.rule_evaluated}-${i}`,
          title: 'Line-item discrepancy',
          description: seg,
          nextStep: 'Compare the invoice line item against the matched purchase order.',
          severity,
          ruleCode: check.rule_evaluated,
        });
      }
      continue;
    }

    if (check.rule_evaluated === 'LINE_ITEM_EXTRACTION_INCOMPLETE') {
      out.push({
        id: check.rule_evaluated,
        title: 'Line items could not be fully read',
        summary: 'The invoice contains a line-item table, so automatic approval was paused for safety.',
        description: check.reason,
        nextStep: 'Inspect the source document table and verify quantities and unit prices manually.',
        severity,
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'PO_REMAINING_BALANCE') {
      const invVal = parseMoney(check.observed_value);
      const availVal = parseMoney(check.expected_value.replace(/[≤<=]/g, ''));
      let diffStr = 'Exceeds balance';
      if (invVal !== null && availVal !== null) {
        const diff = invVal - availVal;
        diffStr = `+$${diff.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
      }
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        summary: 'This invoice would exceed the remaining authorized balance on the purchase order.',
        severity,
        expectedLabel: 'Available',
        expectedValue: check.expected_value.replace(/^<=\s*/, '≤ '),
        observedLabel: 'Invoiced',
        observedValue: check.observed_value,
        diffLabel: 'Over balance',
        diffValue: diffStr,
        nextStep: 'Check whether the purchase order requires an authorized amendment.',
        compareRatio: invVal !== null && availVal !== null ? makeRatio(availVal, invVal) : undefined,
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'CRITICAL_FIELDS_EXTRACTION') {
      const hasPoMissing = check.observed_value.toLowerCase().includes('po_number');
      const hasConflict = check.observed_value.toLowerCase().includes('ambiguous');
      out.push({
        id: check.rule_evaluated,
        title: hasConflict ? 'Conflicting or uncertain information' : 'Required information missing',
        summary: hasPoMissing
          ? 'No unambiguous purchase order reference could be confirmed from the invoice.'
          : 'One or more required fields could not be reliably verified.',
        description: check.reason,
        nextStep: hasPoMissing
          ? 'Request the purchase order reference from the supplier.'
          : 'Inspect the source page and confirm the flagged invoice details.',
        severity,
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'DUPLICATE_FILE_CHECK' || check.rule_evaluated === 'DUPLICATE_INVOICE_NUMBER_CHECK') {
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        summary:
          check.rule_evaluated === 'DUPLICATE_FILE_CHECK'
            ? 'An identical invoice document has already been processed.'
            : 'Another invoice with the same supplier and invoice number exists with different values.',
        description: check.reason,
        nextStep: 'Inspect the previously processed invoice before taking further action.',
        severity,
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'ARITHMETIC_CONSISTENCY') {
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        summary: 'The invoice total does not match the sum of subtotal, tax, and discount.',
        severity,
        expectedLabel: 'Calculated total',
        expectedValue: check.expected_value,
        observedLabel: 'Invoiced total',
        observedValue: check.observed_value,
        diffLabel: 'Status',
        diffValue: 'Mismatch',
        nextStep: 'Verify subtotal, tax, and discount lines against the source PDF.',
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'CURRENCY_MATCH') {
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        summary: 'The invoice currency differs from the matched purchase order currency.',
        severity,
        expectedLabel: 'PO currency',
        expectedValue: check.expected_value,
        observedLabel: 'Invoice currency',
        observedValue: check.observed_value,
        diffLabel: 'Status',
        diffValue: 'Mismatch',
        nextStep: 'Return the invoice to the supplier to reissue in the authorized PO currency.',
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    out.push({
      id: check.rule_evaluated,
      title: formatRuleName(check.rule_evaluated),
      description: check.reason,
      expectedLabel: check.expected_value !== check.observed_value ? 'Expected' : undefined,
      expectedValue: check.expected_value !== check.observed_value ? check.expected_value : undefined,
      observedLabel: check.expected_value !== check.observed_value ? 'Observed' : undefined,
      observedValue: check.expected_value !== check.observed_value ? check.observed_value : undefined,
      nextStep: 'Review the supporting evidence before taking further action.',
      severity,
      ruleCode: check.rule_evaluated,
    });
  }

  return out;
}
