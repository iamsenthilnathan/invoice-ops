from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class UploadResponse(BaseModel):
    run_id: int
    file_name: str
    file_hash: str
    status: str
    current_stage: str
    message: str


class StageEventResponse(BaseModel):
    id: int
    run_id: int
    stage: str
    status: str
    message: Optional[str] = None
    duration_ms: Optional[int] = None
    created_at: datetime


class ValidationOutcomeResponse(BaseModel):
    rule_evaluated: str
    observed_value: str
    expected_value: str
    outcome: str
    reason: str


class POLineItemResponse(BaseModel):
    id: int
    description: str
    quantity: int
    unit_price_cents: int
    line_total_cents: int


class PurchaseOrderSummaryResponse(BaseModel):
    id: int
    po_number: str
    vendor_id: int
    vendor_name: str
    vendor_status: str
    currency: str
    total_amount_cents: int
    invoiced_amount_cents: int
    remaining_balance_cents: int
    status: str
    created_at: datetime


class PurchaseOrderDetailResponse(PurchaseOrderSummaryResponse):
    line_items: List[POLineItemResponse]


class RunSummaryResponse(BaseModel):
    id: int
    file_name: str
    file_hash: str
    status: str
    current_stage: str
    extraction_method: Optional[str] = None
    extraction_confidence: Optional[str] = None
    invoice_number: Optional[str] = None
    po_number: Optional[str] = None
    vendor_name: Optional[str] = None
    currency: Optional[str] = None
    total_amount_cents: Optional[int] = None
    duration_ms: Optional[int] = None
    created_at: datetime
    completed_at: Optional[datetime] = None


class RunDetailResponse(RunSummaryResponse):
    document_path: Optional[str] = None
    invoice_date: Optional[str] = None
    subtotal_cents: Optional[int] = None
    tax_amount_cents: Optional[int] = None
    po_balance_before_cents: Optional[int] = None
    po_balance_after_cents: Optional[int] = None
    matched_purchase_order: Optional[PurchaseOrderSummaryResponse] = None
    extracted_payload: Optional[Dict[str, Any]] = None
    validation_results: List[ValidationOutcomeResponse]
    decision_reasons: List[str]
    plain_language_explanation: str
    recommended_next_action: Optional[str] = None
    error_message: Optional[str] = None
    events: List[StageEventResponse]


class DashboardSummaryResponse(BaseModel):
    total_invoices_processed: int
    processing_count: int
    approved_count: int
    rejected_count: int
    needs_review_count: int
    failed_count: int
    approved_value_by_currency_cents: Dict[str, int]
    median_processing_duration_ms: Optional[int] = None
    automatic_decision_rate: float
    review_reasons_breakdown: Dict[str, int]


class HealthResponse(BaseModel):
    status: str
    database: str
    llm_provider_configured: bool
