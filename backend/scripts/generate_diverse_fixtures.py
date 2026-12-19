"""
Generate a separate, diverse synthetic invoice corpus in backend/test_pdfs_diverse/
using varied vendor layouts, typography, headers, tax/discount formats, scanned
and multi-page structures. Intended for baseline evaluation WITHOUT tuning the
extractor to these fixtures.
"""
import io
import json
import shutil
from pathlib import Path
from typing import List

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas


OUTPUT_DIR = Path(__file__).resolve().parent.parent / "test_pdfs_diverse"


def _styled_header(c: canvas.Canvas, brand: str, subtitle: str, bg_hex: str, y_top: int = 792):
    c.setFillColor(colors.HexColor(bg_hex))
    c.rect(0, y_top - 78, 612, 78, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(44, y_top - 40, brand)
    c.setFont("Helvetica", 9)
    c.drawString(44, y_top - 58, subtitle)
    c.setFillColor(colors.HexColor("#19221E"))


def _make_corporate_invoice(
    path: Path,
    vendor: str,
    tax_id: str,
    inv_no: str,
    inv_date: str,
    po_ref: str | None,
    currency: str,
    items: List[tuple],
    subtotal: str,
    tax: str,
    discount: str,
    total: str,
    accent: str = "#19221E",
):
    c = canvas.Canvas(str(path), pagesize=LETTER)
    _styled_header(c, vendor, f"Tax ID: {tax_id}", accent)

    c.setFont("Helvetica-Bold", 13)
    c.drawString(44, 682, "TAX INVOICE")
    c.setFont("Helvetica", 10)
    c.drawString(44, 662, f"From: {vendor}")
    c.drawString(44, 646, f"Invoice #: {inv_no}")
    c.drawString(44, 630, f"Invoice Date: {inv_date}")
    if po_ref:
        c.drawString(44, 614, f"Purchase Order: {po_ref}")
    c.drawString(44, 598, f"Currency: {currency}")

    # Styled table header
    y = 556
    c.setFillColor(colors.HexColor("#F2F1ED"))
    c.rect(44, y - 6, 524, 22, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#19221E"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(52, y + 2, "Description")
    c.drawRightString(360, y + 2, "Qty")
    c.drawRightString(455, y + 2, "Unit Price")
    c.drawRightString(558, y + 2, "Line Total")

    c.setFont("Helvetica", 9.5)
    y -= 28
    for desc, qty, unit, line_tot in items:
        c.drawString(52, y, desc)
        c.drawRightString(360, y, str(qty))
        c.drawRightString(455, y, unit)
        c.drawRightString(558, y, line_tot)
        c.setStrokeColor(colors.HexColor("#E3E5DF"))
        c.line(44, y - 8, 568, y - 8)
        y -= 26

    y -= 18
    c.setFont("Helvetica", 10)
    c.drawRightString(455, y, "Subtotal:")
    c.drawRightString(558, y, f"{currency} {subtotal}")
    y -= 18
    c.drawRightString(455, y, "Tax:")
    c.drawRightString(558, y, f"{currency} {tax}")
    if discount != "0.00":
        y -= 18
        c.drawRightString(455, y, "Discount:")
        c.drawRightString(558, y, f"-{currency} {discount}")
    y -= 22
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(455, y, "Grand Total:")
    c.drawRightString(558, y, f"{currency} {total}")
    c.save()


def _make_unfamiliar_two_col_invoice(path: Path):
    """Distinct layout: right-aligned invoice metadata, no explicit 'Vendor:' label."""
    c = canvas.Canvas(str(path), pagesize=LETTER)
    c.setFont("Times-Bold", 16)
    c.drawString(50, 740, "NORTHSTAR DATA LABS")
    c.setFont("Times-Roman", 9.5)
    c.drawString(50, 724, "EIN 88-4411220 | billing@northstardata.example")
    c.drawRightString(560, 740, "BILLING STATEMENT")
    c.drawRightString(560, 722, "Ref: NDL-9042")
    c.drawRightString(560, 706, "Issued: 12/14/2026")
    c.drawRightString(560, 690, "Order Ref: PO-2026-1001")
    c.drawString(50, 640, "Analytics Advisory Retainer (1 ea)     $1,200.00")
    c.setFont("Times-Bold", 11)
    c.drawRightString(560, 590, "Balance Payable: $1,200.00")
    c.save()


def _make_scanned_diverse(path: Path):
    img = Image.new("RGB", (1650, 2100), color="#FAF9F6")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    lines = [
        "BILL FROM: Apex Office Supplies LLC",
        "EIN: US-77-1920384",
        "Invoice No: AOS-2026-881",
        "Date: 2026-12-15",
        "PO Number: PO-2026-1002",
        "Currency: USD",
        "",
        "Standing Desk Converters    2    250.00    500.00",
        "Subtotal: $500.00",
        "Tax: $0.00",
        "Total Due: $500.00",
    ]
    y = 140
    for line in lines:
        draw.text((110, y), line, fill="#19221E", font=font)
        y += 52
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()


def generate_diverse(output_dir: Path = OUTPUT_DIR) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)

    _make_corporate_invoice(
        output_dir / "d01_corporate_clean.pdf",
        "Acme Cloud Services Inc.", "US-94-3829104", "ACS-2026-501", "2026-12-12", "PO-2026-1001", "USD",
        [("Enterprise Cloud Compute - Q4", 2, "800.00", "1600.00")],
        "1,600.00", "0.00", "0.00", "1,600.00", "#19221E",
    )

    _make_corporate_invoice(
        output_dir / "d02_tax_and_discount.pdf",
        "Acme Cloud Services Inc.", "US-94-3829104", "ACS-2026-502", "2026-12-13", "PO-2026-1001", "USD",
        [("Managed Database Hosting", 2, "500.00", "1000.00")],
        "1,000.00", "80.00", "50.00", "1,030.00", "#274C77",
    )

    _make_corporate_invoice(
        output_dir / "d03_missing_po.pdf",
        "Apex Office Supplies LLC", "US-77-1920384", "AOS-2026-503", "2026-12-13", None, "USD",
        [("Standing Desk Converters", 1, "250.00", "250.00")],
        "250.00", "0.00", "0.00", "250.00", "#4A5568",
    )

    shutil.copyfile(output_dir / "d01_corporate_clean.pdf", output_dir / "d04_duplicate_copy.pdf")

    _make_corporate_invoice(
        output_dir / "d05_qty_mismatch.pdf",
        "Apex Office Supplies LLC", "US-77-1920384", "AOS-2026-505", "2026-12-14", "PO-2026-1002", "USD",
        [("Standing Desk Converters", 4, "250.00", "1000.00")],
        "1,000.00", "0.00", "0.00", "1,000.00", "#6B4E3D",
    )

    _make_corporate_invoice(
        output_dir / "d06_po_exhaustion.pdf",
        "Acme Cloud Services Inc.", "US-94-3829104", "ACS-2026-506", "2026-12-14", "PO-2026-1001", "USD",
        [("Enterprise Cloud Compute - Q4", 10, "800.00", "8000.00")],
        "8,000.00", "0.00", "0.00", "8,000.00", "#3D405B",
    )

    _make_scanned_diverse(output_dir / "d07_scanned_arial.pdf")
    _make_unfamiliar_two_col_invoice(output_dir / "d08_unfamiliar_layout.pdf")

    ground_truth = {
        "d01_corporate_clean.pdf": {
            "vendor_name": "Acme Cloud Services Inc.",
            "invoice_number": "ACS-2026-501",
            "po_number": "PO-2026-1001",
            "currency": "USD",
            "total_amount": "1600.00",
            "expected_decision": "APPROVED",
        },
        "d02_tax_and_discount.pdf": {
            "vendor_name": "Acme Cloud Services Inc.",
            "invoice_number": "ACS-2026-502",
            "po_number": "PO-2026-1001",
            "currency": "USD",
            "subtotal": "1000.00",
            "tax_amount": "80.00",
            "discount_amount": "50.00",
            "total_amount": "1030.00",
            "expected_decision": "APPROVED",
        },
        "d03_missing_po.pdf": {
            "vendor_name": "Apex Office Supplies LLC",
            "invoice_number": "AOS-2026-503",
            "po_number": None,
            "currency": "USD",
            "total_amount": "250.00",
            "expected_decision": "NEEDS_REVIEW",
        },
        "d04_duplicate_copy.pdf": {
            "vendor_name": "Acme Cloud Services Inc.",
            "invoice_number": "ACS-2026-501",
            "po_number": "PO-2026-1001",
            "total_amount": "1600.00",
            "expected_decision": "REJECTED",
        },
        "d05_qty_mismatch.pdf": {
            "vendor_name": "Apex Office Supplies LLC",
            "invoice_number": "AOS-2026-505",
            "po_number": "PO-2026-1002",
            "total_amount": "1000.00",
            "expected_decision": "NEEDS_REVIEW",
        },
        "d06_po_exhaustion.pdf": {
            "vendor_name": "Acme Cloud Services Inc.",
            "invoice_number": "ACS-2026-506",
            "po_number": "PO-2026-1001",
            "total_amount": "8000.00",
            "expected_decision": "REJECTED",
        },
        "d07_scanned_arial.pdf": {
            "vendor_name": "Apex Office Supplies LLC",
            "invoice_number": "AOS-2026-881",
            "po_number": "PO-2026-1002",
            "total_amount": "500.00",
            "expected_decision": "APPROVED",
        },
        "d08_unfamiliar_layout.pdf": {
            "vendor_name": "Northstar Data Labs",
            "invoice_number": "NDL-9042",
            "po_number": "PO-2026-1001",
            "total_amount": "1200.00",
            "expected_decision": "NEEDS_REVIEW",  # unfamiliar layout, no matching vendor
        },
    }

    (output_dir / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")
    return ground_truth


if __name__ == "__main__":
    gt = generate_diverse()
    print(f"Generated {len(gt)} diverse synthetic fixtures in {OUTPUT_DIR}")
