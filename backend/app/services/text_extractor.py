import os
from dataclasses import dataclass
from typing import List, Optional

import pymupdf


@dataclass(frozen=True)
class PageText:
    page_number: int  # 1-indexed
    text: str
    method: str  # PDF_TEXT | OCR
    char_count: int


@dataclass(frozen=True)
class TextExtractionResult:
    pages: List[PageText]
    full_text: str
    method: str  # PDF_TEXT | OCR | MIXED


_OCR_ENGINE = None


def _get_ocr_engine():
    global _OCR_ENGINE
    if _OCR_ENGINE is None:
        from rapidocr_onnxruntime import RapidOCR

        _OCR_ENGINE = RapidOCR(
            det_use_cuda=False,
            cls_use_cuda=False,
            rec_use_cuda=False,
            use_cls=False,
            intra_op_num_threads=1,
            inter_op_num_threads=1,
            det_limit_side_len=960,
        )
    return _OCR_ENGINE


def _run_ocr_on_page(page: pymupdf.Page, dpi: int = 150) -> str:
    """Rasterize a PyMuPDF page to PNG bytes and run RapidOCR."""
    ocr = _get_ocr_engine()
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB)
    img_bytes = pix.tobytes("png")
    result, _ = ocr(img_bytes)
    if not result:
        return ""
    # Group boxes roughly by vertical Y coordinate to preserve invoice line layout
    items = []
    for entry in result:
        bbox, text, _score = entry
        y_center = sum(pt[1] for pt in bbox) / 4.0
        x_left = min(pt[0] for pt in bbox)
        items.append((y_center, x_left, text))
    items.sort(key=lambda t: (round(t[0] / 12.0), t[1]))

    lines: List[str] = []
    current_y: Optional[int] = None
    current_tokens: List[str] = []
    for y_center, _x_left, text in items:
        bucket = round(y_center / 12.0)
        if current_y is None or bucket == current_y:
            current_tokens.append(text)
            current_y = bucket
        else:
            lines.append("  ".join(current_tokens))
            current_tokens = [text]
            current_y = bucket
    if current_tokens:
        lines.append("  ".join(current_tokens))
    return "\n".join(lines)


def extract_text_from_pdf(
    pdf_bytes: bytes,
    min_native_chars: int = 40,
    ocr_dpi: Optional[int] = None,
) -> TextExtractionResult:
    """
    Extract text page-by-page using PyMuPDF.
    For pages with sparse/no native text (scanned pages), fall back to OCR.
    Supports mixed native-text and scanned PDFs seamlessly.
    """
    resolved_dpi = ocr_dpi if ocr_dpi is not None else int(os.getenv("OCR_DPI", "150"))
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages: List[PageText] = []
    methods_used = set()

    try:
        for idx in range(doc.page_count):
            page = doc[idx]
            page_num = idx + 1
            native_text = (page.get_text("text") or "").strip()
            non_ws_len = len("".join(native_text.split()))

            if non_ws_len >= min_native_chars:
                pages.append(
                    PageText(
                        page_number=page_num,
                        text=native_text,
                        method="PDF_TEXT",
                        char_count=non_ws_len,
                    )
                )
                methods_used.add("PDF_TEXT")
            else:
                ocr_text = _run_ocr_on_page(page, dpi=resolved_dpi).strip()
                pages.append(
                    PageText(
                        page_number=page_num,
                        text=ocr_text,
                        method="OCR",
                        char_count=len("".join(ocr_text.split())),
                    )
                )
                methods_used.add("OCR")
    finally:
        doc.close()

    if methods_used == {"PDF_TEXT"}:
        overall_method = "PDF_TEXT"
    elif methods_used == {"OCR"}:
        overall_method = "OCR"
    else:
        overall_method = "MIXED"

    full_text = "\n\n".join(f"--- PAGE {p.page_number} ({p.method}) ---\n{p.text}" for p in pages)
    return TextExtractionResult(pages=pages, full_text=full_text, method=overall_method)
