import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ai.base import AIProvider
from app.api.routes import _schedule_background, get_ai_provider, get_storage
from app.auth.dependencies import get_db_session, get_session_factory
from app.auth.security import (
    TokenValidationError,
    create_portal_stream_token,
    mint_resubmission_token,
    verify_portal_stream_token,
    verify_resubmission_token,
)
from app.config import settings
from app.models import OnboardingCase, ValidationRun, utcnow
from app.rate_limit import limiter
from app.schemas import CaseCreatedResponse, PortalResubmitInfoOut, VendorFormInput
from app.services.event_bus import stream_run_events
from app.services.pipeline import execute_validation_run
from app.services.submission_helper import (
    create_initial_case_records,
    create_resubmission_records,
)
from app.services.webhook_service import dispatch_webhooks_for_event
from app.storage import LocalFileStorage
from app.utils.pii import mask_form_payload


router = APIRouter(prefix="/api/portal", tags=["vendor-portal"])


@router.post("/submissions", response_model=CaseCreatedResponse, status_code=201)
@limiter.limit("10/minute")
async def portal_submit_onboarding(
    request: Request,
    form_json: str = Form(..., description="JSON payload matching VendorFormInput"),
    tax_doc: UploadFile | None = File(default=None),
    bank_doc: UploadFile | None = File(default=None),
    compliance_doc: UploadFile | None = File(default=None),
    dba_doc: UploadFile | None = File(default=None),
    db: Session = Depends(get_db_session),
    ai_provider: AIProvider = Depends(get_ai_provider),
    storage: LocalFileStorage = Depends(get_storage),
):
    try:
        form = VendorFormInput.model_validate_json(form_json)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=json.loads(exc.json())) from exc

    if form.website_hp and form.website_hp.strip():
        raise HTTPException(status_code=400, detail="Submission rejected by automated spam check.")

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
        submission_channel="vendor_portal",
        actor_label="vendor_portal",
    )

    stream_token = create_portal_stream_token(case.case_id, run.run_id)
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
        stream_url=f"/api/portal/runs/{run.run_id}/stream?token={stream_token}",
        stream_token=stream_token,
    )


@router.get("/runs/{run_id}/stream")
async def portal_stream_run(
    run_id: str,
    request: Request,
    token: str = Query(...),
    db: Session = Depends(get_db_session),
):
    try:
        verify_portal_stream_token(token, run_id)
    except TokenValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    run = db.get(ValidationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")

    db_factory = get_session_factory(request)
    return StreamingResponse(
        stream_run_events(run_id=run_id, db_factory=db_factory, last_event_id=0, portal_safe=True),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/runs/{run_id}/status")
def portal_run_status(
    run_id: str,
    token: str = Query(...),
    db: Session = Depends(get_db_session),
):
    try:
        verify_portal_stream_token(token, run_id)
    except TokenValidationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    run = db.get(ValidationRun, run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Run not found.")
    case = db.get(OnboardingCase, run.case_id)
    if not case:
        raise HTTPException(status_code=404, detail="Case not found.")

    pending_items = []
    resubmit_link_token: str | None = None
    if case.status == "Pending":
        pending_items = [
            {
                "code": f.get("code"),
                "field": f.get("field"),
                "summary": f.get("summary"),
            }
            for f in (run.deterministic_findings_json or [])
            if f.get("severity") == "PENDING_TRIGGER"
        ]
        if run.status == "completed":
            # Provide an active magic link token for immediate portal self-resubmission
            resubmit_link_token = mint_resubmission_token(db, case.case_id)

    vendor_message = ""
    if run.outbound_vendor_email_json:
        vendor_message = run.outbound_vendor_email_json.get("body_markdown", "")

    return {
        "case_id": case.case_id,
        "run_id": run.run_id,
        "status": case.status,
        "run_status": run.status,
        "final_decision": run.final_decision,
        "vendor_code": case.vendor_code if case.status == "Approved" else None,
        "pending_action_items": pending_items,
        "vendor_message": vendor_message,
        "resubmit_token": resubmit_link_token,
        "error_message": "Processing error occurred; please try again." if run.status == "failed" else None,
    }


@router.get("/resubmit/{token}", response_model=PortalResubmitInfoOut)
@limiter.limit("30/minute")
def get_portal_resubmit_info(
    request: Request,
    token: str,
    db: Session = Depends(get_db_session),
):
    try:
        tok_row, case = verify_resubmission_token(db, token)
    except TokenValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    latest_ver = case.versions[-1]
    latest_run = case.runs[-1] if case.runs else None

    pending_items: list[dict] = []
    if latest_run and latest_run.deterministic_findings_json:
        for f in latest_run.deterministic_findings_json:
            if f.get("severity") == "PENDING_TRIGGER":
                pending_items.append(
                    {
                        "code": f.get("code"),
                        "field": f.get("field"),
                        "summary": f.get("summary"),
                    }
                )

    # Also include any manual clarification message from compliance reviewer
    for ev in reversed(case.audit_events):
        if ev.event_type == "manual_review" and ev.to_state == "Pending":
            rationale = (ev.details_json or {}).get("rationale")
            if rationale:
                pending_items.insert(
                    0,
                    {
                        "code": "REVIEWER_CLARIFICATION",
                        "field": None,
                        "summary": rationale,
                    },
                )
            break

    failing_text = " ".join(
        f"{p.get('field') or ''} {p.get('code') or ''} {p.get('summary') or ''}".lower()
        for p in pending_items
    )
    uploaded_slots = [
        {
            "slot_name": d.slot_name,
            "filename": d.filename,
            "action_required": d.slot_name in failing_text
            or (d.slot_name == "bank_doc" and "invoice" in failing_text)
            or (d.slot_name == "compliance_doc" and ("expired" in failing_text or "coi" in failing_text)),
        }
        for d in latest_ver.documents
    ]

    safe_form = mask_form_payload(latest_ver.form_payload_json)
    return PortalResubmitInfoOut(
        case_id=case.case_id,
        legal_name=case.legal_name,
        trade_name=case.trade_name,
        entity_type=case.entity_type,
        declared_jurisdiction=case.declared_jurisdiction,
        eu_country_code=case.eu_country_code,
        resubmission_count=case.resubmission_count,
        max_resubmissions=settings.max_resubmissions,
        attempts_remaining=max(0, settings.max_resubmissions - case.resubmission_count),
        expires_at=tok_row.expires_at,
        safe_form_payload=safe_form,
        pending_action_items=pending_items,
        uploaded_slots=uploaded_slots,
    )


@router.post("/resubmit/{token}", response_model=CaseCreatedResponse, status_code=201)
@limiter.limit("10/minute")
async def portal_resubmit_with_token(
    request: Request,
    token: str,
    form_json: str | None = Form(default=None),
    tax_doc: UploadFile | None = File(default=None),
    bank_doc: UploadFile | None = File(default=None),
    compliance_doc: UploadFile | None = File(default=None),
    dba_doc: UploadFile | None = File(default=None),
    db: Session = Depends(get_db_session),
    ai_provider: AIProvider = Depends(get_ai_provider),
    storage: LocalFileStorage = Depends(get_storage),
):
    try:
        tok_row, case = verify_resubmission_token(db, token)
    except TokenValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    prev_ver = case.versions[-1]
    prev_raw = prev_ver.form_payload_json

    if form_json:
        try:
            form = VendorFormInput.model_validate_json(form_json)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=json.loads(exc.json())) from exc
    else:
        form = VendorFormInput.model_validate(prev_raw)

    # Restore unmasked sensitive values if vendor kept masked placeholder unchanged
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

    tok_row.used_at = utcnow()
    db.commit()

    version, run, unchanged_failed_slots, protected_slots = await create_resubmission_records(
        db=db,
        case=case,
        form=form,
        uploaded_map=uploaded_map,
        storage=storage,
        actor_label="vendor_portal_magic_link",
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

    stream_token = create_portal_stream_token(case.case_id, run.run_id)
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
        stream_url=f"/api/portal/runs/{run.run_id}/stream?token={stream_token}",
        stream_token=stream_token,
    )
