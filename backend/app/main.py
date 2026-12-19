import hashlib
import os
import statistics
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from app.db.database import SessionLocal, engine
from app.db.migrations import run_migrations
from app.db.models import ExecutionStageEvent, InvoiceRun, PurchaseOrder, Vendor
from app.db.seed import seed_database
from app.schemas.api import (
    DashboardSummaryResponse,
    HealthResponse,
    POLineItemResponse,
    PurchaseOrderDetailResponse,
    PurchaseOrderSummaryResponse,
    RunDetailResponse,
    RunSummaryResponse,
    StageEventResponse,
    UploadResponse,
    ValidationOutcomeResponse,
)
from app.services.extractor import LLMInvoiceExtractor
from app.services.pdf_ingestion import (
    FileSizeError,
    InvalidFileTypeError,
    PDFCorruptedError,
    PDFPasswordProtectedError,
    validate_and_ingest_pdf,
)
from app.services.workflow import execute_invoice_workflow


UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(Path(__file__).resolve().parent.parent / "uploads")))
DEMO_DIR = Path(__file__).resolve().parent.parent / "demo_invoices"
UPLOAD_RATE_LIMIT_PER_MIN = int(os.getenv("UPLOAD_RATE_LIMIT_PER_MIN", "15"))
PUBLIC_DEMO_MODE = os.getenv("PUBLIC_DEMO_MODE", "false").strip().lower() in ("1", "true", "yes")


def _allowed_demo_hashes() -> set[str]:
    hashes: set[str] = set()
    for item in DEMO_SAMPLES:
        p = DEMO_DIR / item["file_name"]
        if p.is_file():
            hashes.add(hashlib.sha256(p.read_bytes()).hexdigest())
    return hashes

DEMO_SAMPLES = [
    {"file_name": "demo_01_clean_approved.pdf", "label": "Clean invoice (Approved)", "description": "Standard digital invoice matching PO-2026-1001."},
    {"file_name": "demo_02_quantity_discrepancy.pdf", "label": "Quantity discrepancy (Review)", "description": "Bills 4 units against a PO quantity of 2."},
    {"file_name": "demo_03_duplicate.pdf", "label": "Duplicate invoice (Rejected)", "description": "Exact copy of demo_01 under a different filename."},
    {"file_name": "demo_04_exceeds_po_balance.pdf", "label": "Exceeds PO balance (Rejected)", "description": "Requests $9,000.00 against $8,400.00 remaining PO balance."},
    {"file_name": "demo_05_scanned_ocr.pdf", "label": "Scanned invoice (OCR)", "description": "Image-only PDF processed via OCR fallback."},
    {"file_name": "demo_06_unfamiliar_ai_assisted.pdf", "label": "Unfamiliar layout (AI-assisted)", "description": "Unlabeled statement exercising live hybrid Groq recovery."},
]


def _init_db(target_engine, session_factory: sessionmaker) -> None:
    run_migrations(target_engine)
    with session_factory() as db:
        seed_database(db)


def _po_to_summary(po: PurchaseOrder) -> PurchaseOrderSummaryResponse:
    return PurchaseOrderSummaryResponse(
        id=po.id,
        po_number=po.po_number,
        vendor_id=po.vendor_id,
        vendor_name=po.vendor.name,
        vendor_status=po.vendor.status,
        currency=po.currency,
        total_amount_cents=po.total_amount_cents,
        invoiced_amount_cents=po.invoiced_amount_cents,
        remaining_balance_cents=po.remaining_balance_cents,
        status=po.status,
        created_at=po.created_at,
    )


def _run_to_summary(db: Session, run: InvoiceRun) -> RunSummaryResponse:
    po_number = run.purchase_order.po_number if run.purchase_order else None
    vendor_name = None
    if run.vendor_id:
        v = db.query(Vendor).filter(Vendor.id == run.vendor_id).first()
        vendor_name = v.name if v else None
    if not vendor_name and run.extracted_payload:
        vendor_name = (run.extracted_payload.get("vendor_name") or {}).get("value")
    if not po_number and run.extracted_payload:
        po_number = (run.extracted_payload.get("po_number") or {}).get("value")

    return RunSummaryResponse(
        id=run.id,
        file_name=run.file_name,
        file_hash=run.file_hash,
        status=run.status,
        current_stage=run.current_stage,
        extraction_method=run.extraction_method,
        extraction_confidence=run.extraction_confidence,
        invoice_number=run.invoice_number,
        po_number=po_number,
        vendor_name=vendor_name,
        currency=run.currency,
        total_amount_cents=run.total_amount_cents,
        duration_ms=run.duration_ms,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


def create_app(
    custom_engine=None,
    custom_session_factory: Optional[sessionmaker] = None,
    custom_upload_dir: Optional[Path] = None,
) -> FastAPI:
    app_engine = custom_engine or engine
    app_session_factory = custom_session_factory or SessionLocal
    app_upload_dir = custom_upload_dir or UPLOAD_DIR

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        app_upload_dir.mkdir(parents=True, exist_ok=True)
        _init_db(app_engine, app_session_factory)
        yield

    app = FastAPI(
        title="Invoice-to-Decision AP Automation API",
        version="0.3.0",
        description="AI-assisted Accounts Payable ingestion, extraction, PO matching, and deterministic approval engine.",
        lifespan=lifespan,
    )

    cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in cors_origins if o.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_session():
        db = app_session_factory()
        try:
            yield db
        finally:
            db.close()

    upload_hits: Dict[str, deque] = defaultdict(deque)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.get("/api/health", response_model=HealthResponse, tags=["System"])
    def health(db: Session = Depends(get_session)):
        db.execute(text("SELECT 1"))
        return HealthResponse(
            status="ok",
            database="connected",
            llm_provider_configured=LLMInvoiceExtractor().is_configured,
        )

    @app.get("/api/samples", tags=["Samples"])
    def list_samples():
        return [s for s in DEMO_SAMPLES if (DEMO_DIR / s["file_name"]).is_file()]

    @app.get("/api/samples/{file_name}", tags=["Samples"])
    def download_sample(file_name: str):
        safe = Path(file_name).name
        allowed = {s["file_name"] for s in DEMO_SAMPLES}
        if safe not in allowed:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample invoice not found.")
        path = DEMO_DIR / safe
        if not path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Sample invoice file is missing.")
        return FileResponse(
            path=str(path),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{safe}"'},
        )

    @app.post(
        "/api/invoices/upload",
        response_model=UploadResponse,
        status_code=status.HTTP_202_ACCEPTED,
        tags=["Invoices"],
    )
    async def upload_invoice(
        request: Request,
        background_tasks: BackgroundTasks,
        file: UploadFile = File(...),
        db: Session = Depends(get_session),
    ):
        # Basic per-IP sliding-window upload rate limit for public demo protection
        client_ip = request.client.host if request.client else "unknown"
        now = time.monotonic()
        bucket = upload_hits[client_ip]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= UPLOAD_RATE_LIMIT_PER_MIN:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Upload rate limit exceeded. Please wait a minute before uploading again.",
            )
        bucket.append(now)

        raw_bytes = await file.read()
        file_name = file.filename or "upload.pdf"

        try:
            ingested = validate_and_ingest_pdf(raw_bytes, file_name)
        except (InvalidFileTypeError, FileSizeError) as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        except (PDFPasswordProtectedError, PDFCorruptedError) as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        if PUBLIC_DEMO_MODE and ingested.file_hash not in _allowed_demo_hashes():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Public demo mode accepts only the supplied synthetic sample invoices. Download a sample from the upload dialog to test the workflow.",
            )

        app_upload_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"{ingested.file_hash[:16]}_{Path(ingested.file_name).name}"
        stored_path = app_upload_dir / stored_name
        stored_path.write_bytes(ingested.raw_bytes)

        run = InvoiceRun(
            file_name=ingested.file_name,
            file_hash=ingested.file_hash,
            document_path=str(stored_path),
            status="PROCESSING",
            current_stage="Received",
        )
        db.add(run)
        db.flush()
        db.add(
            ExecutionStageEvent(
                run_id=run.id,
                stage="Received",
                status="COMPLETED",
                message=f"Validated PDF '{ingested.file_name}' ({ingested.page_count} page(s), sha256={ingested.file_hash[:12]}...).",
                duration_ms=0,
            )
        )
        db.commit()
        db.refresh(run)

        background_tasks.add_task(
            execute_invoice_workflow,
            run_id=run.id,
            file_bytes=ingested.raw_bytes,
            session_factory=app_session_factory,
        )

        return UploadResponse(
            run_id=run.id,
            file_name=run.file_name,
            file_hash=run.file_hash,
            status=run.status,
            current_stage=run.current_stage,
            message="Invoice accepted and queued for background processing.",
        )

    @app.get("/api/runs", response_model=List[RunSummaryResponse], tags=["Runs"])
    def list_runs(
        status_filter: Optional[str] = Query(default=None, alias="status"),
        limit: int = Query(default=100, ge=1, le=500),
        db: Session = Depends(get_session),
    ):
        q = db.query(InvoiceRun).order_by(InvoiceRun.id.desc())
        if status_filter:
            q = q.filter(InvoiceRun.status == status_filter.upper())
        runs = q.limit(limit).all()
        return [_run_to_summary(db, r) for r in runs]

    @app.get("/api/runs/{run_id}", response_model=RunDetailResponse, tags=["Runs"])
    def get_run(run_id: int, db: Session = Depends(get_session)):
        run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).first()
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run #{run_id} not found.")

        summary = _run_to_summary(db, run)
        reasons = run.decision_reasons or []
        if run.status == "FAILED":
            explanation = run.error_message or "Processing failed due to an unexpected error."
        elif run.status == "PROCESSING":
            explanation = f"Invoice is currently being processed (stage: {run.current_stage})."
        else:
            explanation = " ".join(reasons) if reasons else f"Final decision: {run.status}."

        events = (
            db.query(ExecutionStageEvent)
            .filter(ExecutionStageEvent.run_id == run_id)
            .order_by(ExecutionStageEvent.id.asc())
            .all()
        )
        matched_po = _po_to_summary(run.purchase_order) if run.purchase_order else None

        return RunDetailResponse(
            **summary.model_dump(),
            document_path=run.document_path,
            invoice_date=run.invoice_date,
            subtotal_cents=run.subtotal_cents,
            tax_amount_cents=run.tax_amount_cents,
            po_balance_before_cents=run.po_balance_before_cents,
            po_balance_after_cents=run.po_balance_after_cents,
            matched_purchase_order=matched_po,
            extracted_payload=run.extracted_payload,
            validation_results=[
                ValidationOutcomeResponse(
                    rule_evaluated=v.rule_evaluated,
                    observed_value=v.observed_value,
                    expected_value=v.expected_value,
                    outcome=v.outcome,
                    reason=v.reason,
                )
                for v in run.validation_results
            ],
            decision_reasons=reasons,
            plain_language_explanation=explanation,
            recommended_next_action=run.recommended_next_action,
            error_message=run.error_message,
            events=[
                StageEventResponse(
                    id=e.id,
                    run_id=e.run_id,
                    stage=e.stage,
                    status=e.status,
                    message=e.message,
                    duration_ms=e.duration_ms,
                    created_at=e.created_at,
                )
                for e in events
            ],
        )

    @app.get("/api/runs/{run_id}/events", response_model=List[StageEventResponse], tags=["Runs"])
    def get_run_events(run_id: int, db: Session = Depends(get_session)):
        exists = db.query(InvoiceRun.id).filter(InvoiceRun.id == run_id).first()
        if exists is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run #{run_id} not found.")
        events = (
            db.query(ExecutionStageEvent)
            .filter(ExecutionStageEvent.run_id == run_id)
            .order_by(ExecutionStageEvent.id.asc())
            .all()
        )
        return [
            StageEventResponse(
                id=e.id,
                run_id=e.run_id,
                stage=e.stage,
                status=e.status,
                message=e.message,
                duration_ms=e.duration_ms,
                created_at=e.created_at,
            )
            for e in events
        ]

    @app.get("/api/runs/{run_id}/document", tags=["Runs"])
    def get_run_document(run_id: int, db: Session = Depends(get_session)):
        run = db.query(InvoiceRun).filter(InvoiceRun.id == run_id).first()
        if run is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Run #{run_id} not found.")
        if not run.document_path:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No stored document for this run.")

        upload_root = app_upload_dir.resolve()
        candidate = Path(run.document_path).resolve()
        try:
            candidate.relative_to(upload_root)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Stored document path is outside the allowed upload directory.",
            ) from exc

        if not candidate.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF file was not found.")

        safe_name = Path(run.file_name).name or f"invoice-{run_id}.pdf"
        return FileResponse(
            path=str(candidate),
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{safe_name}"'},
        )

    @app.get("/api/purchase-orders", response_model=List[PurchaseOrderSummaryResponse], tags=["Purchase Orders"])
    def list_purchase_orders(db: Session = Depends(get_session)):
        pos = db.query(PurchaseOrder).order_by(PurchaseOrder.id.asc()).all()
        return [_po_to_summary(po) for po in pos]

    @app.get("/api/purchase-orders/{po_id}", response_model=PurchaseOrderDetailResponse, tags=["Purchase Orders"])
    def get_purchase_order(po_id: int, db: Session = Depends(get_session)):
        po = db.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).first()
        if po is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Purchase Order #{po_id} not found.")
        summary = _po_to_summary(po)
        return PurchaseOrderDetailResponse(
            **summary.model_dump(),
            line_items=[
                POLineItemResponse(
                    id=li.id,
                    description=li.description,
                    quantity=li.quantity,
                    unit_price_cents=li.unit_price_cents,
                    line_total_cents=li.line_total_cents,
                )
                for li in po.line_items
            ],
        )

    @app.get("/api/dashboard/summary", response_model=DashboardSummaryResponse, tags=["Dashboard"])
    def dashboard_summary(db: Session = Depends(get_session)):
        runs = db.query(InvoiceRun).all()
        total = len(runs)
        processing = sum(1 for r in runs if r.status == "PROCESSING")
        approved = sum(1 for r in runs if r.status == "APPROVED")
        rejected = sum(1 for r in runs if r.status == "REJECTED")
        needs_review = sum(1 for r in runs if r.status == "NEEDS_REVIEW")
        failed = sum(1 for r in runs if r.status == "FAILED")

        approved_by_cur: Dict[str, int] = {}
        for r in runs:
            if r.status == "APPROVED" and r.total_amount_cents is not None:
                cur = (r.currency or "USD").upper()
                approved_by_cur[cur] = approved_by_cur.get(cur, 0) + r.total_amount_cents

        durations = [r.duration_ms for r in runs if r.duration_ms is not None]
        median_dur = int(statistics.median(durations)) if durations else None

        completed = approved + rejected + needs_review
        auto_rate = round((approved + rejected) / completed, 4) if completed > 0 else 0.0

        review_breakdown: Dict[str, int] = {}
        for r in runs:
            if r.status == "NEEDS_REVIEW":
                for check in r.validation_results:
                    if check.outcome == "WARN":
                        review_breakdown[check.rule_evaluated] = review_breakdown.get(check.rule_evaluated, 0) + 1

        return DashboardSummaryResponse(
            total_invoices_processed=total,
            processing_count=processing,
            approved_count=approved,
            rejected_count=rejected,
            needs_review_count=needs_review,
            failed_count=failed,
            approved_value_by_currency_cents=approved_by_cur,
            median_processing_duration_ms=median_dur,
            automatic_decision_rate=auto_rate,
            review_reasons_breakdown=review_breakdown,
        )

    # Serve built React SPA when deployed as a single container
    static_dir = Path(os.getenv("STATIC_DIR", str(Path(__file__).resolve().parent.parent.parent / "frontend" / "dist")))
    if static_dir.is_dir():
        import mimetypes
        mimetypes.add_type("application/javascript", ".mjs")
        assets_dir = static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="static-assets")

        static_root = static_dir.resolve()
        index_html = static_root / "index.html"

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="API endpoint not found.")
            candidate = (static_root / full_path).resolve()
            try:
                candidate.relative_to(static_root)
            except ValueError as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid path.") from exc
            if full_path and candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(index_html))

    return app


app = create_app()
