export type DecisionStatus = 'APPROVED' | 'NEEDS_REVIEW' | 'REJECTED' | 'PROCESSING' | 'FAILED';

export type RuleOutcome = 'PASS' | 'WARN' | 'FAIL';

export interface ExtractedField<T = string | number | null> {
  value: T | null;
  confidence: string | number;
  evidence: string | null;
  page_number: number | null;
  status: 'VERIFIED' | 'MISSING' | 'AMBIGUOUS';
}

export interface InvoiceLineItem {
  description: string;
  quantity: string | number;
  unit_price: string | number;
  line_total: string | number;
  evidence?: string | null;
  page_number?: number | null;
}

export interface ExtractedPayload {
  vendor_name?: ExtractedField<string>;
  vendor_tax_id?: ExtractedField<string>;
  invoice_number?: ExtractedField<string>;
  invoice_date?: ExtractedField<string>;
  po_number?: ExtractedField<string>;
  currency?: ExtractedField<string>;
  subtotal?: ExtractedField<string | number>;
  tax_amount?: ExtractedField<string | number>;
  discount_amount?: ExtractedField<string | number>;
  total_amount?: ExtractedField<string | number>;
  line_items?: InvoiceLineItem[];
  overall_confidence?: string | number;
  extraction_method?: string | null;
  warnings?: string[];
}

export interface StageEvent {
  id: number;
  run_id: number;
  stage: string;
  status: 'STARTED' | 'COMPLETED' | 'FAILED';
  message: string | null;
  duration_ms: number | null;
  created_at: string;
}

export interface ValidationOutcome {
  rule_evaluated: string;
  observed_value: string;
  expected_value: string;
  outcome: RuleOutcome;
  reason: string;
}

export interface PurchaseOrderSummary {
  id: number;
  po_number: string;
  vendor_id: number;
  vendor_name: string;
  vendor_status: string;
  currency: string;
  total_amount_cents: number;
  invoiced_amount_cents: number;
  remaining_balance_cents: number;
  status: string;
  created_at: string;
}

export interface POLineItem {
  id: number;
  description: string;
  quantity: number;
  unit_price_cents: number;
  line_total_cents: number;
}

export interface PurchaseOrderDetail extends PurchaseOrderSummary {
  line_items: POLineItem[];
}

export interface RunSummary {
  id: number;
  file_name: string;
  file_hash: string;
  status: DecisionStatus;
  current_stage: string;
  extraction_method: string | null;
  extraction_confidence: string | null;
  invoice_number: string | null;
  po_number: string | null;
  vendor_name: string | null;
  currency: string | null;
  total_amount_cents: number | null;
  duration_ms: number | null;
  created_at: string;
  completed_at: string | null;
}

export interface RunDetail extends RunSummary {
  document_path: string | null;
  invoice_date: string | null;
  subtotal_cents: number | null;
  tax_amount_cents: number | null;
  po_balance_before_cents: number | null;
  po_balance_after_cents: number | null;
  matched_purchase_order: PurchaseOrderSummary | null;
  extracted_payload: ExtractedPayload | null;
  validation_results: ValidationOutcome[];
  decision_reasons: string[];
  plain_language_explanation: string;
  recommended_next_action: string | null;
  error_message: string | null;
  events: StageEvent[];
}

export interface DashboardSummary {
  total_invoices_processed: number;
  processing_count: number;
  approved_count: number;
  rejected_count: number;
  needs_review_count: number;
  failed_count: number;
  approved_value_by_currency_cents: Record<string, number>;
  median_processing_duration_ms: number | null;
  automatic_decision_rate: number;
  review_reasons_breakdown: Record<string, number>;
}
