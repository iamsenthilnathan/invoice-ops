import type { ValidationOutcome } from '../types/api';
import { formatRuleName } from './format';

export interface StructuredDiscrepancy {
  id: string;
  title: string;
  context?: string;
  severity: 'warn' | 'fail';
  expectedLabel?: string;
  expectedValue?: string;
  observedLabel?: string;
  observedValue?: string;
  diffLabel?: string;
  diffValue?: string;
  description?: string;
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

/**
 * Parse real backend validation outcomes into structured, human-readable
 * discrepancy cards. Never fabricates values or hardcodes fixture data.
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
        // Quantity exceeds PO quantity
        const mQty = seg.match(/'([^']+)':\s*quantity\s+([\d.]+)\s+exceeds\s+PO\s+quantity\s+([\d.]+)/i);
        if (mQty) {
          const [, itemName, invQtyRaw, poQtyRaw] = mQty;
          const invQty = Number(invQtyRaw);
          const poQty = Number(poQtyRaw);
          const pct = formatPercentDiff(poQty, invQty);
          out.push({
            id: `${check.rule_evaluated}-qty-${i}`,
            title: 'Quantity exceeds purchase order',
            context: itemName,
            severity,
            expectedLabel: 'Expected',
            expectedValue: `${poQtyRaw} units`,
            observedLabel: 'Invoiced',
            observedValue: `${invQtyRaw} units`,
            diffLabel: 'Difference',
            diffValue: pct ?? `${invQty - poQty > 0 ? '+' : ''}${invQty - poQty} units`,
            ruleCode: check.rule_evaluated,
          });
          continue;
        }

        // Unit price differs from PO price
        const mPrice = seg.match(/'([^']+)':\s*unit price\s+([$€£₹]?[\d,.]+)\s+differs from PO price\s+([$€£₹]?[\d,.]+)/i);
        if (mPrice) {
          const [, itemName, invPriceRaw, poPriceRaw] = mPrice;
          const invPrice = parseMoney(invPriceRaw);
          const poPrice = parseMoney(poPriceRaw);
          const pct = invPrice !== null && poPrice !== null ? formatPercentDiff(poPrice, invPrice) : null;
          out.push({
            id: `${check.rule_evaluated}-price-${i}`,
            title: 'Unit price differs from purchase order',
            context: itemName,
            severity,
            expectedLabel: 'Expected',
            expectedValue: poPriceRaw,
            observedLabel: 'Invoiced',
            observedValue: invPriceRaw,
            diffLabel: 'Difference',
            diffValue: pct ?? 'Unavailable',
            ruleCode: check.rule_evaluated,
          });
          continue;
        }

        // Generic line-item issue
        out.push({
          id: `${check.rule_evaluated}-${i}`,
          title: 'Line-item discrepancy',
          description: seg,
          severity,
          ruleCode: check.rule_evaluated,
        });
      }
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
        severity,
        expectedLabel: 'Available',
        expectedValue: check.expected_value.replace(/^<=\s*/, '≤ '),
        observedLabel: 'Invoiced',
        observedValue: check.observed_value,
        diffLabel: 'Over balance',
        diffValue: diffStr,
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'ARITHMETIC_CONSISTENCY') {
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        severity,
        expectedLabel: 'Expected total',
        expectedValue: check.expected_value,
        observedLabel: 'Invoiced total',
        observedValue: check.observed_value,
        diffLabel: 'Status',
        diffValue: 'Mismatch',
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    if (check.rule_evaluated === 'CURRENCY_MATCH') {
      out.push({
        id: check.rule_evaluated,
        title: formatRuleName(check.rule_evaluated),
        severity,
        expectedLabel: 'PO currency',
        expectedValue: check.expected_value,
        observedLabel: 'Invoice currency',
        observedValue: check.observed_value,
        diffLabel: 'Status',
        diffValue: 'Mismatch',
        ruleCode: check.rule_evaluated,
      });
      continue;
    }

    // Default structured card for duplicate, missing fields, closed PO, vendor mismatch, etc.
    out.push({
      id: check.rule_evaluated,
      title: formatRuleName(check.rule_evaluated),
      description: check.reason,
      severity,
      expectedLabel: check.expected_value !== check.observed_value ? 'Expected' : undefined,
      expectedValue: check.expected_value !== check.observed_value ? check.expected_value : undefined,
      observedLabel: check.expected_value !== check.observed_value ? 'Observed' : undefined,
      observedValue: check.expected_value !== check.observed_value ? check.observed_value : undefined,
      ruleCode: check.rule_evaluated,
    });
  }

  return out;
}
