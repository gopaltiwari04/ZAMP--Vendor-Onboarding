import asyncio
import json
from pathlib import Path
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ai.base import AIProvider
from app.ai.gemini_provider import GeminiAIProvider
from app.api.demo_presets import list_demo_presets, resolve_preset_file
from app.auth.dependencies import get_db_session, get_session_factory, require_ops_user
from app.config import settings
from app.models import (
    OnboardingCase,
    SanctionsWatchlist,
    SubmissionVersion,
    UploadedDocument,
    User,
    ValidationRun,
    VendorMasterRegistry,
)
from app.schemas import (
    AuditEventOut,
    CaseCreatedResponse,
    CaseDetailOut,
    CaseSummaryOut,
    DocumentSummary,
    EmailDeliveryOut,
    ValidationRunOut,
    VendorFormInput,
    VersionDetailOut,
)
from app.services.event_bus import stream_run_events
from app.services.pipeline import execute_validation_run
from app.services.submission_helper import (
    DOCUMENT_SLOTS,
    create_initial_case_records,
    create_resubmission_records,
)
from app.services.webhook_service import dispatch_webhooks_for_event
from app.storage import LocalFileStorage
from app.utils.pii import mask_extracted_doc, mask_form_payload
from fixtures.generate_fixtures import GENERATED_ROOT


router = APIRouter(prefix="/api", tags=["vendor-onboarding"])


def get_ai_provider(request: Request) -> AIProvider:
    override = getattr(request.app.state, "ai_provider", None)
    if override is not None:
        return override
    return GeminiAIProvider()


def get_storage(request: Request) -> LocalFileStorage:
    override = getattr(request.app.state, "storage", None)
    if override is not None:
        return override
    return LocalFileStorage()


def _schedule_background(request: Request, coro) -> None:
    tasks: set[asyncio.Task] = getattr(request.app.state, "background_tasks", set())
    task = asyncio.create_task(coro)
    tasks.add(task)
    task.add_done_callback(tasks.discard)


def _case_to_summary(case: OnboardingCase, db: Session) -> CaseSummaryOut:
    latest_run = (
        db.query(ValidationRun)
        .filter(ValidationRun.case_id == case.case_id)
        .order_by(ValidationRun.started_at.desc())
        .first()
    )
    duration_ms: int | None = None
    if latest_run and latest_run.started_at and latest_run.completed_at:
        delta = latest_run.completed_at.replace(tzinfo=None) - latest_run.started_at.replace(tzinfo=None)
        duration_ms = max(0, int(delta.total_seconds() * 1000))
    return CaseSummaryOut(
        case_id=case.case_id,
        status=case.status,
        current_version=case.current_version,
        resubmission_count=case.resubmission_count,
        declared_jurisdiction=case.declared_jurisdiction,
        eu_country_code=case.eu_country_code,
        legal_name=case.legal_name,
        trade_name=case.trade_name,
        entity_type=case.entity_type,
        contact_email=case.contact_email,
        vendor_code=case.vendor_code,
        submission_channel=case.submission_channel,
        review_source=case.review_source,
        reviewed_by_email=case.reviewed_by_email,
        reviewed_at=case.reviewed_at,
        latest_run_id=latest_run.run_id if latest_run else None,
        latest_decision=latest_run.final_decision if latest_run else None,
        latest_run_duration_ms=duration_ms,
        created_at=case.created_at,
        updated_at=case.updated_at,
    )


@router.get("/health")
def health_check():
    db_url = settings.resolved_database_url
    backend = "postgres" if "postgresql" in db_url else "sqlite"
    return {
        "status": "ok",
        "service": settings.app_name,
        "environment": settings.environment,
        "database_backend": backend,
        "storage_backend": "s3" if settings.is_s3_configured else "local",
        "email_mode": settings.email_mode,
        "gemini_configured": settings.is_gemini_configured,
        "gemini_model": settings.gemini_model,
        "primary_model": settings.gemini_model,
        "gemini_fallback_models": settings.gemini_fallback_model_list,
        "fallback_models": settings.gemini_fallback_model_list,
        "fixtures_ready": (GENERATED_ROOT / "manifest.json").exists(),
        "demo_login_enabled": settings.enable_demo_login,
        "demo_tools_enabled": settings.enable_demo_tools,
    }


@router.post("/cases", response_model=CaseCreatedResponse, status_code=201)
async def create_onboarding_case(
    request: Request,
    form_json: str = Form(..., description="JSON payload matching VendorFormInput"),
    tax_doc: UploadFile | None = File(default=None),
    bank_doc: UploadFile | None = File(default=None),
    compliance_doc: UploadFile | None = File(default=None),
    dba_doc: UploadFile | None = File(default=None),
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
    ai_provider: AIProvider = Depends(get_ai_provider),
    storage: LocalFileStorage = Depends(get_storage),
):
    try:
        form = VendorFormInput.model_validate_json(form_json)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=json.loads(exc.json())) from exc

    uploads: list[tuple[str, UploadFile]] = []
    for slot_name, upload in (
        ("tax_doc", tax_doc),
        ("bank_doc", bank_doc),
        ("compliance_doc", compliance_doc),
        ("dba_doc", dba_doc),
    ):
        if upload is not None and upload.filename:
            uploads.append((slot_name, upload))

    case, run, protected_slots = await create_initial_case_records(
        db=db,
        form=form,
        uploads=uploads,
        storage=storage,
        submission_channel="ops_console",
        actor_label=user.email,
    )

    db_factory = get_session_factory(request)
    _schedule_background(
        request,
        execute_validation_run(
            run_id=run.run_id,
            db_factory=db_factory,
            ai_provider=ai_provider,
            storage=storage,
            password_protected_slots=protected_slots,
        ),
    )

    return CaseCreatedResponse(
        case_id=case.case_id,
        run_id=run.run_id,
        version_number=1,
        status="Submitted",
        stream_url=f"/api/runs/{run.run_id}/stream",
    )


@router.get("/runs/{run_id}/stream")
async def stream_validation_run(
    run_id: str,
    request: Request,
    after_event_id: int = Query(default=0, ge=0),
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    run = db.get(ValidationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail=f"Validation run '{run_id}' not found.")

    effective_after = after_event_id
    if last_event_id and last_event_id.isdigit():
        effective_after = max(effective_after, int(last_event_id))

    db_factory = get_session_factory(request)
    return StreamingResponse(
        stream_run_events(run_id=run_id, db_factory=db_factory, last_event_id=effective_after),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/cases", response_model=list[CaseSummaryOut])
def list_cases(
    status: str | None = Query(default=None),
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    query = db.query(OnboardingCase)
    if status:
        query = query.filter(OnboardingCase.status == status)
    cases = query.order_by(OnboardingCase.updated_at.desc()).all()
    return [_case_to_summary(c, db) for c in cases]


@router.get("/cases/{case_id}", response_model=CaseDetailOut)
def get_case_detail(
    case_id: str,
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")

    summary = _case_to_summary(case, db)
    versions_out: list[VersionDetailOut] = []
    for ver in case.versions:
        docs_out = [
            DocumentSummary(
                doc_id=d.doc_id,
                slot_name=d.slot_name,
                filename=d.filename,
                mime_type=d.mime_type,
                file_size_bytes=d.file_size_bytes,
                sha256_hash=d.sha256_hash,
                storage_provider=d.storage_provider,
                classified_type=d.classified_type,
                legibility_score=d.legibility_score,
                extracted_json=mask_extracted_doc(d.extracted_json),
                visual_anomaly_flags_json=d.visual_anomaly_flags_json,
            )
            for d in ver.documents
        ]
        versions_out.append(
            VersionDetailOut(
                version_id=ver.version_id,
                version_number=ver.version_number,
                form_payload_json=mask_form_payload(ver.form_payload_json),
                diff_from_previous_json=ver.diff_from_previous_json,
                submitted_at=ver.submitted_at,
                documents=docs_out,
            )
        )

    runs_out = [
        ValidationRunOut(
            run_id=r.run_id,
            version_id=r.version_id,
            status=r.status,
            final_decision=r.final_decision,
            deterministic_findings_json=r.deterministic_findings_json or [],
            ai_reasoning_json=r.ai_reasoning_json,
            ai_summary=r.ai_summary,
            outbound_vendor_email_json=r.outbound_vendor_email_json,
            internal_alert_json=r.internal_alert_json,
            error_message=r.error_message,
            started_at=r.started_at,
            completed_at=r.completed_at,
        )
        for r in case.runs
    ]

    events_out = [
        AuditEventOut(
            event_id=e.event_id,
            case_id=e.case_id,
            run_id=e.run_id,
            event_type=e.event_type,
            stage=e.stage,
            from_state=e.from_state,
            to_state=e.to_state,
            actor=e.actor,
            message=e.message,
            details_json=e.details_json or {},
            timestamp=e.timestamp,
        )
        for e in case.audit_events
    ]

    emails_out = [
        EmailDeliveryOut(
            id=ed.id,
            case_id=ed.case_id,
            run_id=ed.run_id,
            recipient=ed.recipient,
            intended_recipient=ed.intended_recipient,
            email_type=ed.email_type,
            subject=ed.subject,
            provider=ed.provider,
            provider_message_id=ed.provider_message_id,
            status=ed.status,
            error_message=ed.error_message,
            sent_at=ed.sent_at,
        )
        for ed in case.email_deliveries
    ]

    return CaseDetailOut(
        **summary.model_dump(),
        pii_masked=True,
        versions=versions_out,
        runs=runs_out,
        audit_events=events_out,
        email_deliveries=emails_out,
    )


@router.post("/cases/{case_id}/resubmit", response_model=CaseCreatedResponse, status_code=201)
async def resubmit_onboarding_case(
    case_id: str,
    request: Request,
    form_json: str | None = Form(default=None, description="Updated VendorFormInput JSON (optional)"),
    tax_doc: UploadFile | None = File(default=None),
    bank_doc: UploadFile | None = File(default=None),
    compliance_doc: UploadFile | None = File(default=None),
    dba_doc: UploadFile | None = File(default=None),
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
    ai_provider: AIProvider = Depends(get_ai_provider),
    storage: LocalFileStorage = Depends(get_storage),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")

    prev_version = case.versions[-1]
    if form_json:
        try:
            form = VendorFormInput.model_validate_json(form_json)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=json.loads(exc.json())) from exc
    else:
        form = VendorFormInput.model_validate(prev_version.form_payload_json)

    # Restore unmasked fields if caller sent back masked UI placeholders ("••••1234")
    prev_raw = prev_version.form_payload_json
    for sensitive_key in ("tax_id", "secondary_tax_id", "bank_account_number"):
        val = getattr(form, sensitive_key)
        if isinstance(val, str) and "•" in val and prev_raw.get(sensitive_key):
            setattr(form, sensitive_key, prev_raw[sensitive_key])

    uploaded_map: dict[str, UploadFile] = {}
    for slot_name, upload in (
        ("tax_doc", tax_doc),
        ("bank_doc", bank_doc),
        ("compliance_doc", compliance_doc),
        ("dba_doc", dba_doc),
    ):
        if upload is not None and upload.filename:
            uploaded_map[slot_name] = upload

    version, run, unchanged_failed_slots, protected_slots = await create_resubmission_records(
        db=db,
        case=case,
        form=form,
        uploaded_map=uploaded_map,
        storage=storage,
        actor_label=user.email,
    )

    await dispatch_webhooks_for_event(
        db=db,
        event_type="case.resubmitted",
        case_id=case.case_id,
        payload={
            "event": "case.resubmitted",
            "case_id": case.case_id,
            "version_number": version.version_number,
            "legal_name": case.legal_name,
        },
    )

    db_factory = get_session_factory(request)
    _schedule_background(
        request,
        execute_validation_run(
            run_id=run.run_id,
            db_factory=db_factory,
            ai_provider=ai_provider,
            storage=storage,
            unchanged_failed_slots=unchanged_failed_slots,
            password_protected_slots=protected_slots,
        ),
    )

    return CaseCreatedResponse(
        case_id=case.case_id,
        run_id=run.run_id,
        version_number=version.version_number,
        status="Resubmitted",
        stream_url=f"/api/runs/{run.run_id}/stream",
    )


@router.get("/cases/{case_id}/documents/{doc_id}")
def download_document(
    case_id: str,
    doc_id: str,
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
    storage: LocalFileStorage = Depends(get_storage),
):
    doc = db.get(UploadedDocument, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    ver = db.get(SubmissionVersion, doc.version_id)
    if not ver or ver.case_id != case_id:
        raise HTTPException(status_code=404, detail="Document does not belong to specified case.")
    try:
        data = storage.read_document_bytes(
            storage_provider=doc.storage_provider,
            storage_key=doc.storage_key,
            storage_path=doc.storage_path,
            file_bytes_fallback=doc.file_bytes,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Document file bytes unavailable.") from exc
    return Response(
        content=data,
        media_type=doc.mime_type,
        headers={"Content-Disposition": f'inline; filename="{doc.filename}"'},
    )


@router.get("/registry")
def get_reference_registries(
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    vendors = db.query(VendorMasterRegistry).order_by(VendorMasterRegistry.created_at.desc()).all()
    watchlist = db.query(SanctionsWatchlist).all()
    return {
        "vendor_master_registry": [
            {
                "vendor_code": v.vendor_code,
                "case_id": v.case_id,
                "legal_name": v.legal_name,
                "jurisdiction": v.jurisdiction,
                "tax_id": v.tax_id,
                "bank_routing_code": v.bank_routing_code,
                "bank_account_number": v.bank_account_number,
                "iban": v.iban,
                "status": v.status,
            }
            for v in vendors
        ],
        "sanctions_watchlist": [
            {
                "entry_id": w.entry_id,
                "entity_name": w.entity_name,
                "aliases": w.aliases_json,
                "tax_id": w.tax_id,
                "bank_account_number": w.bank_account_number,
                "source_list": w.source_list,
                "reason": w.reason,
                "active": w.active,
            }
            for w in watchlist
        ],
    }


@router.get("/demo-presets")
def get_demo_presets(_user: User = Depends(require_ops_user)):
    if not settings.enable_demo_tools:
        raise HTTPException(status_code=403, detail="Sandbox demo presets are disabled in this environment.")
    return {"presets": list_demo_presets()}


@router.get("/demo-presets/{preset_id}/files/{slot}")
def get_demo_preset_file(
    preset_id: str,
    slot: str,
    _user: User = Depends(require_ops_user),
):
    if not settings.enable_demo_tools:
        raise HTTPException(status_code=403, detail="Sandbox demo presets are disabled in this environment.")
    try:
        file_path, fname, mime = resolve_preset_file(preset_id, slot)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return FileResponse(path=file_path, media_type=mime, filename=fname)
