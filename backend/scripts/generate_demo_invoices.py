"""
Generate the 6 dedicated synthetic demonstration invoices in backend/demo_invoices/.
Each invoice produces a predictable outcome through the real pipeline without
hardcoding any decisions.
"""
import io
import shutil
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas


OUTPUT_DIR = Path(__file__).resolve().parent.parent / "demo_invoices"


def _make_corp(path: Path, vendor: str, inv_no: str, po_ref: str, currency: str, desc: str, qty: int, unit: str, total: str, accent: str = "#19221E"):
    c = canvas.Canvas(str(path), pagesize=LETTER)
    c.setFillColor(colors.HexColor(accent))
    c.rect(0, 732, 612, 60, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(42, 758, vendor)
    c.setFont("Helvetica", 8)
    c.drawRightString(568, 760, "SYNTHETIC DEMO INVOICE")

    c.setFillColor(colors.HexColor("#19221E"))
    c.setFont("Helvetica", 10)
    y = 696
    for ln in (
        f"Supplier: {vendor}",
        f"Invoice ID: {inv_no}",
        "Issued: 2026-12-19",
        f"Order Ref: {po_ref}",
        f"Currency: {currency}",
    ):
        c.drawString(42, y, ln)
        y -= 17

    y -= 26
    c.setFont("Helvetica-Bold", 9)
    c.drawString(42, y, "Description")
    c.drawRightString(360, y, "Qty")
    c.drawRightString(455, y, "Unit Price")
    c.drawRightString(560, y, "Line Total")
    y -= 20
    c.setFont("Helvetica", 9.5)
    c.drawString(42, y, desc)
    c.drawRightString(360, y, str(qty))
    c.drawRightString(455, y, unit)
    c.drawRightString(560, y, total)

    y -= 36
    c.setFont("Helvetica", 10)
    c.drawRightString(455, y, "Subtotal:")
    c.drawRightString(560, y, f"{currency} {total}")
    y -= 18
    c.drawRightString(455, y, "Tax:")
    c.drawRightString(560, y, f"{currency} 0.00")
    y -= 22
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(455, y, "Total Payable:")
    c.drawRightString(560, y, f"{currency} {total}")
    c.save()


def _make_scanned(path: Path):
    img = Image.new("RGB", (1650, 2100), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 28)
    except Exception:
        font = ImageFont.load_default()
    lines = [
        "SYNTHETIC DEMO INVOICE (SCANNED)",
        "Vendor: Apex Office Supplies LLC",
        "Invoice Number: DEMO-SCAN-005",
        "Invoice Date: 2026-12-19",
        "PO Reference: PO-2026-1002",
        "Currency: USD",
        "",
        "Standing Desk Converters  1  250.00  250.00",
        "Subtotal: $250.00",
        "Tax: $0.00",
        "Total Due: $250.00",
    ]
    y = 140
    for ln in lines:
        draw.text((100, y), ln, fill="#19221E", font=font)
        y += 54
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=buf.getvalue())
    doc.save(str(path))
    doc.close()


def _make_unlabeled_ai(path: Path):
    c = canvas.Canvas(str(path), pagesize=LETTER)
    c.setFillColor(colors.HexColor("#19221E"))
    c.setFont("Helvetica-Bold", 17)
    c.drawString(44, 735, "Acme Cloud Services Inc.")
    c.setFont("Helvetica", 8)
    c.setFillColor(colors.HexColor("#68716C"))
    c.drawString(44, 718, "SYNTHETIC DEMO INVOICE")
    c.setFillColor(colors.HexColor("#19221E"))
    c.setFont("Helvetica", 10)
    c.drawRightString(564, 738, "STATEMENT OF CHARGES")
    c.drawRightString(564, 720, "DEMO-AI-006")
    c.drawRightString(564, 704, "2026-12-19")
    c.drawString(44, 670, "Customer order: PO-2026-1001")
    c.drawString(44, 632, "Managed database advisory (USD)")
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(564, 596, "Please remit USD 300.00")
    c.save()


def _make_corp_multi(path: Path, vendor: str, inv_no: str, po_ref: str, currency: str, items: list, total: str, accent: str = "#4A3F35"):
    c = canvas.Canvas(str(path), pagesize=LETTER)
    c.setFillColor(colors.HexColor(accent))
    c.rect(0, 732, 612, 60, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(42, 758, vendor)
    c.setFont("Helvetica", 8)
    c.drawRightString(568, 760, "SYNTHETIC DEMO INVOICE")

    c.setFillColor(colors.HexColor("#19221E"))
    c.setFont("Helvetica", 10)
    y = 696
    for ln in (
        f"Supplier: {vendor}",
        f"Invoice ID: {inv_no}",
        "Issued: 2026-12-19",
        f"Order Ref: {po_ref}",
        f"Currency: {currency}",
    ):
        c.drawString(42, y, ln)
        y -= 17

    y -= 26
    c.setFont("Helvetica-Bold", 9)
    c.drawString(42, y, "Description")
    c.drawRightString(360, y, "Qty")
    c.drawRightString(455, y, "Unit Price")
    c.drawRightString(560, y, "Line Total")
    y -= 20
    c.setFont("Helvetica", 9.5)
    for desc, qty, unit, line_total in items:
        c.drawString(42, y, desc)
        c.drawRightString(360, y, str(qty))
        c.drawRightString(455, y, unit)
        c.drawRightString(560, y, line_total)
        y -= 18

    y -= 22
    c.setFont("Helvetica", 10)
    c.drawRightString(455, y, "Subtotal:")
    c.drawRightString(560, y, f"{currency} {total}")
    y -= 18
    c.drawRightString(455, y, "Tax:")
    c.drawRightString(560, y, f"{currency} 0.00")
    y -= 22
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(455, y, "Total Payable:")
    c.drawRightString(560, y, f"{currency} {total}")
    c.save()


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    _make_corp(OUTPUT_DIR / "demo_01_clean_approved.pdf", "Acme Cloud Services Inc.", "DEMO-2026-001", "PO-2026-1001", "USD", "Enterprise Cloud Compute - Q4", 2, "800.00", "1600.00", "#19221E")
    _make_corp(OUTPUT_DIR / "demo_02_quantity_discrepancy.pdf", "Apex Office Supplies LLC", "DEMO-2026-002", "PO-2026-1002", "USD", "Standing Desk Converters", 4, "250.00", "1000.00", "#334155")
    shutil.copyfile(OUTPUT_DIR / "demo_01_clean_approved.pdf", OUTPUT_DIR / "demo_03_duplicate.pdf")
    _make_corp_multi(
        OUTPUT_DIR / "demo_04_exceeds_po_balance.pdf",
        "Acme Cloud Services Inc.",
        "DEMO-2026-004",
        "PO-2026-1001",
        "USD",
        [
            ("Enterprise Cloud Compute - Q4", 10, "800.00", "8000.00"),
            ("Managed Database Hosting", 2, "500.00", "1000.00"),
        ],
        "9000.00",
        "#4A3F35",
    )
    _make_scanned(OUTPUT_DIR / "demo_05_scanned_ocr.pdf")
    _make_unlabeled_ai(OUTPUT_DIR / "demo_06_unfamiliar_ai_assisted.pdf")
    print(f"Generated 6 synthetic demo invoices in {OUTPUT_DIR}")


if __name__ == "__main__":
    main()
