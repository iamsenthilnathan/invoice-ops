from decimal import Decimal
from unittest.mock import MagicMock, patch

import httpx

from app.config import ToleranceConfig
from app.db.seed import normalize_name
from app.schemas.decision import DecisionStatus
from app.schemas.invoice import ExtractedField, ExtractedInvoice
from app.services.decision_engine import (
    DuplicateContext,
    POContext,
    POLineItemContext,
    evaluate_invoice_decision,
)
from app.services.extractor import LLMInvoiceExtractor, extract_invoice_structured
from app.services.text_extractor import PageText, TextExtractionResult


def _make_po():
    return POContext(
        po_number="PO-2026-1001",
        vendor_name="Acme Cloud Services Inc.",
        vendor_normalized_name=normalize_name("Acme Cloud Services Inc."),
        vendor_status="ACTIVE",
        po_status="OPEN",
        total_amount_cents=1000000,
        invoiced_amount_cents=0,
        currency="USD",
        line_items=[
            POLineItemContext(
                description="Enterprise Cloud Compute - Q4",
                quantity=10,
                unit_price_cents=80000,
                line_total_cents=800000,
            )
        ],
    )


def test_incomplete_line_items_when_table_detected_needs_review():
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme Cloud Services Inc.", confidence=Decimal("0.95"), evidence="v"),
        invoice_number=ExtractedField(value="INV-LI-MISS", confidence=Decimal("0.95"), evidence="i"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.95"), evidence="p"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.95"), evidence="USD"),
        subtotal=ExtractedField(value=Decimal("800.00"), confidence=Decimal("0.95"), evidence="800.00"),
        tax_amount=ExtractedField(value=Decimal("0.00"), confidence=Decimal("0.95"), evidence="0.00"),
        total_amount=ExtractedField(value=Decimal("800.00"), confidence=Decimal("0.95"), evidence="800.00"),
        line_items=[],
        line_items_expected=True,
    )
    res = evaluate_invoice_decision(inv, _make_po(), DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "LINE_ITEM_EXTRACTION_INCOMPLETE" and c.outcome == "WARN" for c in res.checks)


def test_ocr_vendor_whitespace_collapse_routes_to_review():
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Acme CloudServicesInc.", confidence=Decimal("0.88"), evidence="v"),
        invoice_number=ExtractedField(value="INV-OCR-V1", confidence=Decimal("0.88"), evidence="i"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.88"), evidence="p"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.88"), evidence="USD"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.88"), evidence="500.00"),
        extraction_method="OCR+DETERMINISTIC_FALLBACK",
    )
    res = evaluate_invoice_decision(inv, _make_po(), DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.NEEDS_REVIEW
    assert any(c.rule_evaluated == "VENDOR_MATCH" and c.outcome == "WARN" for c in res.checks)


def test_distinct_ocr_vendor_still_rejected():
    inv = ExtractedInvoice(
        vendor_name=ExtractedField(value="Completely Different Corp", confidence=Decimal("0.88"), evidence="v"),
        invoice_number=ExtractedField(value="INV-OCR-V2", confidence=Decimal("0.88"), evidence="i"),
        po_number=ExtractedField(value="PO-2026-1001", confidence=Decimal("0.88"), evidence="p"),
        currency=ExtractedField(value="USD", confidence=Decimal("0.88"), evidence="USD"),
        total_amount=ExtractedField(value=Decimal("500.00"), confidence=Decimal("0.88"), evidence="500.00"),
        extraction_method="OCR+DETERMINISTIC_FALLBACK",
    )
    res = evaluate_invoice_decision(inv, _make_po(), DuplicateContext(), ToleranceConfig())
    assert res.status == DecisionStatus.REJECTED


def test_groq_adapter_retries_429_and_tracks_usage():
    r_429 = httpx.Response(429, headers={"retry-after": "0.01"}, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"))
    r_200 = httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": '{"vendor_name":{"value":"Acme Cloud Services Inc.","confidence":0.95,"evidence":"Vendor: Acme Cloud Services Inc.","page_number":1},"invoice_number":{"value":"INV-G1","confidence":0.95,"evidence":"Invoice Number: INV-G1","page_number":1},"po_number":{"value":"PO-2026-1001","confidence":0.95,"evidence":"PO Reference: PO-2026-1001","page_number":1},"currency":{"value":"USD","confidence":0.95,"evidence":"USD","page_number":1},"total_amount":{"value":"500.00","confidence":0.95,"evidence":"Total Due: $500.00","page_number":1},"line_items":[]}'}}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 60, "total_tokens": 180},
        },
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
    )

    sample = "Vendor: Acme Cloud Services Inc.\nInvoice Number: INV-G1\nPO Reference: PO-2026-1001\nCurrency: USD\nTotal Due: $500.00"
    extraction = TextExtractionResult(
        pages=[PageText(page_number=1, text=sample, method="PDF_TEXT", char_count=len(sample))],
        full_text=sample,
        method="PDF_TEXT",
    )

    llm = LLMInvoiceExtractor(max_retries=1, timeout_seconds=5.0)
    llm.provider = "groq"
    llm.api_key = "test-placeholder-key"
    llm.base_url = "https://api.groq.com/openai/v1"
    llm.model = "openai/gpt-oss-120b"

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.side_effect = [r_429, r_200]

    with patch("app.services.extractor.httpx.Client", return_value=mock_client), patch("app.services.extractor.time.sleep"):
        inv = llm.extract(extraction)

    assert inv.vendor_name.value == "Acme Cloud Services Inc."
    assert inv.total_amount.value == Decimal("500.00")
    assert llm.last_usage["requests"] == 2
    assert llm.last_usage["total_tokens"] == 180


def test_groq_malformed_json_falls_back_deterministically():
    r_bad = httpx.Response(
        200,
        json={"choices": [{"message": {"content": "not valid json {{"}}]},
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
    )
    sample = "ACME CLOUD SERVICES INC.\nInvoice Number: INV-BAD-JSON\nPO Reference: PO-2026-1001\nCurrency: USD\nSubtotal: $400.00\nTax: $0.00\nTotal Due: $400.00"
    extraction = TextExtractionResult(
        pages=[PageText(page_number=1, text=sample, method="PDF_TEXT", char_count=len(sample))],
        full_text=sample,
        method="PDF_TEXT",
    )
    llm = LLMInvoiceExtractor(max_retries=0)
    llm.provider = "groq"
    llm.api_key = "test-placeholder-key"

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.return_value = r_bad

    with patch("app.services.extractor.httpx.Client", return_value=mock_client):
        inv = extract_invoice_structured(extraction, llm_extractor=llm)

    assert inv.invoice_number.value == "INV-BAD-JSON"
    assert inv.total_amount.value == Decimal("400.00")
    assert any("retained deterministic extraction" in w.lower() for w in inv.warnings)
