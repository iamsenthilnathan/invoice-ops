from sqlalchemy.orm import Session
from app.db.models import Vendor, PurchaseOrder, POLineItem, ToleranceSetting


def normalize_name(name: str) -> str:
    return " ".join(name.strip().lower().split())


def seed_database(db: Session) -> None:
    """Idempotently seed realistic synthetic vendors, purchase orders, and tolerance config."""
    if db.query(Vendor).count() > 0:
        return

    # Default tolerance settings
    db.add(
        ToleranceSetting(
            amount_variance_pct="0.02",
            amount_variance_abs_cents=500,  # $5.00
            tax_variance_pct="0.01",
            min_extraction_confidence="0.80",
        )
    )

    vendors = [
        Vendor(
            name="Acme Cloud Services Inc.",
            normalized_name=normalize_name("Acme Cloud Services Inc."),
            tax_id="US-94-3829104",
            status="ACTIVE",
        ),
        Vendor(
            name="Apex Office Supplies LLC",
            normalized_name=normalize_name("Apex Office Supplies LLC"),
            tax_id="US-77-1920384",
            status="ACTIVE",
        ),
        Vendor(
            name="Vertex Logistics Corp",
            normalized_name=normalize_name("Vertex Logistics Corp"),
            tax_id="US-52-8847120",
            status="ACTIVE",
        ),
        Vendor(
            name="Legacy Hardware Co.",
            normalized_name=normalize_name("Legacy Hardware Co."),
            tax_id="US-11-0029384",
            status="INACTIVE",
        ),
    ]
    db.add_all(vendors)
    db.flush()

    acme, apex, vertex, legacy = vendors

    pos = [
        PurchaseOrder(
            po_number="PO-2026-1001",
            vendor_id=acme.id,
            currency="USD",
            total_amount_cents=1000000,  # $10,000.00
            invoiced_amount_cents=0,
            status="OPEN",
            line_items=[
                POLineItem(
                    description="Enterprise Cloud Compute - Q4",
                    quantity=10,
                    unit_price_cents=80000,
                    line_total_cents=800000,
                ),
                POLineItem(
                    description="Managed Database Hosting",
                    quantity=4,
                    unit_price_cents=50000,
                    line_total_cents=200000,
                ),
            ],
        ),
        PurchaseOrder(
            po_number="PO-2026-1002",
            vendor_id=apex.id,
            currency="USD",
            total_amount_cents=250000,  # $2,500.00
            invoiced_amount_cents=100000,  # $1,000.00 already invoiced
            status="PARTIALLY_INVOICED",
            line_items=[
                POLineItem(
                    description="Ergonomic Office Chairs",
                    quantity=5,
                    unit_price_cents=40000,
                    line_total_cents=200000,
                ),
                POLineItem(
                    description="Standing Desk Converters",
                    quantity=2,
                    unit_price_cents=25000,
                    line_total_cents=50000,
                ),
            ],
        ),
        PurchaseOrder(
            po_number="PO-2026-1003",
            vendor_id=vertex.id,
            currency="USD",
            total_amount_cents=500000,  # $5,000.00
            invoiced_amount_cents=500000,
            status="CLOSED",
            line_items=[
                POLineItem(
                    description="Freight & Customs Brokerage",
                    quantity=1,
                    unit_price_cents=500000,
                    line_total_cents=500000,
                ),
            ],
        ),
        PurchaseOrder(
            po_number="PO-2026-1004",
            vendor_id=legacy.id,
            currency="USD",
            total_amount_cents=150000,  # $1,500.00
            invoiced_amount_cents=0,
            status="OPEN",
            line_items=[
                POLineItem(
                    description="Network Switches",
                    quantity=3,
                    unit_price_cents=50000,
                    line_total_cents=150000,
                ),
            ],
        ),
    ]
    db.add_all(pos)
    db.commit()
