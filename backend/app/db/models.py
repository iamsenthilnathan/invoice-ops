from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    JSON,
)
from sqlalchemy.orm import DeclarativeBase, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Vendor(Base):
    __tablename__ = "vendors"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(255), nullable=False)
    normalized_name = Column(String(255), nullable=False, index=True)
    tax_id = Column(String(64), nullable=True)
    status = Column(String(32), nullable=False, default="ACTIVE")  # ACTIVE | INACTIVE
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    purchase_orders = relationship("PurchaseOrder", back_populates="vendor")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    po_number = Column(String(64), nullable=False, unique=True, index=True)
    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=False)
    currency = Column(String(8), nullable=False, default="USD")
    total_amount_cents = Column(Integer, nullable=False)
    invoiced_amount_cents = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="OPEN")  # OPEN | PARTIALLY_INVOICED | CLOSED | CANCELLED
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    vendor = relationship("Vendor", back_populates="purchase_orders")
    line_items = relationship("POLineItem", back_populates="purchase_order", cascade="all, delete-orphan")
    invoice_runs = relationship("InvoiceRun", back_populates="purchase_order")

    @property
    def remaining_balance_cents(self) -> int:
        return max(0, self.total_amount_cents - self.invoiced_amount_cents)


class POLineItem(Base):
    __tablename__ = "po_line_items"

    id = Column(Integer, primary_key=True, autoincrement=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=False)
    description = Column(String(255), nullable=False)
    quantity = Column(Integer, nullable=False)
    unit_price_cents = Column(Integer, nullable=False)
    line_total_cents = Column(Integer, nullable=False)

    purchase_order = relationship("PurchaseOrder", back_populates="line_items")


class InvoiceRun(Base):
    __tablename__ = "invoice_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    file_name = Column(String(255), nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)
    document_path = Column(String(512), nullable=True)
    content_fingerprint = Column(String(64), nullable=True, index=True)
    status = Column(String(32), nullable=False, default="PROCESSING")  # PROCESSING | APPROVED | NEEDS_REVIEW | REJECTED | FAILED
    current_stage = Column(String(64), nullable=False, default="Received")
    extraction_method = Column(String(64), nullable=True)  # PDF_TEXT | OCR | MIXED | ...
    extraction_confidence = Column(String(16), nullable=True)
    currency = Column(String(8), nullable=True)

    vendor_id = Column(Integer, ForeignKey("vendors.id"), nullable=True)
    po_id = Column(Integer, ForeignKey("purchase_orders.id"), nullable=True)
    invoice_number = Column(String(128), nullable=True, index=True)
    invoice_date = Column(String(32), nullable=True)
    subtotal_cents = Column(Integer, nullable=True)
    tax_amount_cents = Column(Integer, nullable=True)
    total_amount_cents = Column(Integer, nullable=True)
    po_balance_before_cents = Column(Integer, nullable=True)
    po_balance_after_cents = Column(Integer, nullable=True)
    recommended_next_action = Column(Text, nullable=True)
    error_message = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)

    extracted_payload = Column(JSON, nullable=True)
    decision_reasons = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    purchase_order = relationship("PurchaseOrder", back_populates="invoice_runs")
    stage_events = relationship("ExecutionStageEvent", back_populates="run", cascade="all, delete-orphan")
    validation_results = relationship("ValidationResult", back_populates="run", cascade="all, delete-orphan")


class ExecutionStageEvent(Base):
    __tablename__ = "execution_stage_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("invoice_runs.id"), nullable=False, index=True)
    stage = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False)  # STARTED | COMPLETED | FAILED
    message = Column(Text, nullable=True)
    duration_ms = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    run = relationship("InvoiceRun", back_populates="stage_events")


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(Integer, ForeignKey("invoice_runs.id"), nullable=False, index=True)
    rule_evaluated = Column(String(128), nullable=False)
    observed_value = Column(Text, nullable=False)
    expected_value = Column(Text, nullable=False)
    outcome = Column(String(16), nullable=False)  # PASS | WARN | FAIL
    reason = Column(Text, nullable=False)

    run = relationship("InvoiceRun", back_populates="validation_results")


class ToleranceSetting(Base):
    __tablename__ = "tolerance_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    amount_variance_pct = Column(String(16), nullable=False, default="0.02")
    amount_variance_abs_cents = Column(Integer, nullable=False, default=500)
    tax_variance_pct = Column(String(16), nullable=False, default="0.01")
    min_extraction_confidence = Column(String(16), nullable=False, default="0.80")
