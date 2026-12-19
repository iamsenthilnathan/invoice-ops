import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Union

import pymupdf


class PDFIngestionError(Exception):
    """Base error for PDF validation and ingestion failures."""


class InvalidFileTypeError(PDFIngestionError):
    pass


class FileSizeError(PDFIngestionError):
    pass


class PDFPasswordProtectedError(PDFIngestionError):
    pass


class PDFCorruptedError(PDFIngestionError):
    pass


@dataclass(frozen=True)
class IngestedDocument:
    file_name: str
    file_hash: str
    file_size_bytes: int
    page_count: int
    raw_bytes: bytes


MAX_PDF_SIZE_BYTES = 20 * 1024 * 1024  # 20 MB


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_and_ingest_pdf(
    file_bytes: bytes,
    file_name: str,
    max_size_bytes: int = MAX_PDF_SIZE_BYTES,
) -> IngestedDocument:
    """
    Validate file type, size, readability, and encryption state of a PDF.
    Computes SHA-256 hash on the raw bytes.
    """
    if not file_bytes or len(file_bytes) == 0:
        raise FileSizeError("Uploaded PDF file is empty.")

    if len(file_bytes) > max_size_bytes:
        raise FileSizeError(
            f"PDF size ({len(file_bytes)} bytes) exceeds maximum allowed ({max_size_bytes} bytes)."
        )

    if not file_name.lower().endswith(".pdf"):
        raise InvalidFileTypeError(f"Unsupported file extension for '{file_name}'. Expected '.pdf'.")

    if not file_bytes.lstrip().startswith(b"%PDF-"):
        raise InvalidFileTypeError("File header does not match a valid PDF document (%PDF-).")

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise PDFCorruptedError(f"Unable to open PDF '{file_name}': {exc}") from exc

    try:
        if doc.needs_pass:
            raise PDFPasswordProtectedError(
                f"PDF '{file_name}' is password-protected and cannot be processed automatically."
            )
        if doc.page_count < 1:
            raise PDFCorruptedError(f"PDF '{file_name}' contains no pages.")
        page_count = doc.page_count
    finally:
        doc.close()

    return IngestedDocument(
        file_name=file_name,
        file_hash=compute_sha256(file_bytes),
        file_size_bytes=len(file_bytes),
        page_count=page_count,
        raw_bytes=file_bytes,
    )


def ingest_pdf_from_path(path: Union[str, Path], max_size_bytes: int = MAX_PDF_SIZE_BYTES) -> IngestedDocument:
    p = Path(path)
    return validate_and_ingest_pdf(p.read_bytes(), p.name, max_size_bytes=max_size_bytes)
