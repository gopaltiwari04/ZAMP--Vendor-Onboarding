import csv
from datetime import UTC, datetime, timedelta
import hmac
import io
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db_session, require_admin, require_ops_user
from app.auth.security import mint_resubmission_token
from app.config import settings
from app.models import (
    AuditEvent,
    EmailDelivery,
    OnboardingCase,
    ResubmissionToken,
    SubmissionVersion,
    UploadedDocument,
    User,
    ValidationRun,
    VendorMasterRegistry,
    WebhookDelivery,
    WebhookEndpoint,
    utcnow,
)
from app.schemas import WebhookCreateRequest, WebhookDeliveryOut, WebhookEndpointOut
from app.seed import SEED_VENDORS, seed_reference_data
from app.services.email_service import build_email_content, dispatch_email
from app.services.webhook_service import deliver_to_endpoint


router = APIRouter(prefix="/api", tags=["enterprise-integrations"])


@router.get("/webhooks")
def list_webhooks(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db_session),
):
    endpoints = db.query(WebhookEndpoint).order_by(WebhookEndpoint.created_at.desc()).all()
    deliveries = (
        db.query(WebhookDelivery)
        .order_by(WebhookDelivery.delivered_at.desc())
        .limit(30)
        .all()
    )
    return {
        "endpoints": [
            WebhookEndpointOut(
                id=e.id,
                url=e.url,
                description=e.description,
                events=e.events_json or [],
                is_active=e.is_active,
                created_by=e.created_by,
                created_at=e.created_at,
            )
            for e in endpoints
        ],
        "deliveries": [
            WebhookDeliveryOut(
                id=d.id,
                endpoint_id=d.endpoint_id,
                case_id=d.case_id,
                event_type=d.event_type,
                http_status=d.http_status,
                success=d.success,
                error_message=d.error_message,
                attempt_count=d.attempt_count,
                delivered_at=d.delivered_at,
            )
            for d in deliveries
        ],
    }


@router.post("/webhooks", response_model=WebhookEndpointOut, status_code=201)
def create_webhook(
    payload: WebhookCreateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db_session),
):
    if not payload.url.startswith(("http://", "https://")):
        raise HTTPException(status_code=400, detail="Webhook URL must start with http:// or https://.")
    ep = WebhookEndpoint(
        id=f"WHK-{uuid.uuid4().hex[:10].upper()}",
        url=payload.url.strip(),
        description=payload.description.strip(),
        events_json=payload.events,
        signing_secret=(payload.signing_secret or settings.webhook_signing_secret).strip(),
        is_active=True,
        created_by=admin.email,
    )
    db.add(ep)
    db.commit()
    db.refresh(ep)
    return WebhookEndpointOut(
        id=ep.id,
        url=ep.url,
        description=ep.description,
        events=ep.events_json or [],
        is_active=ep.is_active,
        created_by=ep.created_by,
        created_at=ep.created_at,
    )


@router.delete("/webhooks/{endpoint_id}")
def delete_webhook(
    endpoint_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db_session),
):
    ep = db.get(WebhookEndpoint, endpoint_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found.")
    db.query(WebhookDelivery).filter(WebhookDelivery.endpoint_id == endpoint_id).delete()
    db.delete(ep)
    db.commit()
    return {"status": "deleted", "id": endpoint_id}


@router.post("/webhooks/{endpoint_id}/test", response_model=WebhookDeliveryOut)
async def test_webhook_endpoint(
    endpoint_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db_session),
):
    ep = db.get(WebhookEndpoint, endpoint_id)
    if not ep:
        raise HTTPException(status_code=404, detail="Webhook endpoint not found.")
    delivery = await deliver_to_endpoint(
        db=db,
        endpoint=ep,
        event_type="webhook.test",
        payload={
            "event": "webhook.test",
            "triggered_by": admin.email,
            "timestamp": utcnow().isoformat(),
            "message": "VendorGate Ops test webhook delivery.",
        },
        case_id=None,
    )
    return WebhookDeliveryOut(
        id=delivery.id,
        endpoint_id=delivery.endpoint_id,
        case_id=delivery.case_id,
        event_type=delivery.event_type,
        http_status=delivery.http_status,
        success=delivery.success,
        error_message=delivery.error_message,
        attempt_count=delivery.attempt_count,
        delivered_at=delivery.delivered_at,
    )


@router.get("/registry/export.csv")
def export_registry_csv(
    _user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    vendors = db.query(VendorMasterRegistry).order_by(VendorMasterRegistry.created_at.desc()).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "vendor_code",
            "case_id",
            "legal_name",
            "jurisdiction",
            "tax_id",
            "bank_routing_code",
            "bank_account_number",
            "iban",
            "status",
            "created_at",
        ]
    )
    for v in vendors:
        writer.writerow(
            [
                v.vendor_code,
                v.case_id or "",
                v.legal_name,
                v.jurisdiction,
                v.tax_id,
                v.bank_routing_code or "",
                v.bank_account_number or "",
                v.iban or "",
                v.status,
                v.created_at.isoformat() if v.created_at else "",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vendor_master_registry.csv"'},
    )


@router.post("/cron/send-reminders")
async def send_sla_reminders(
    x_cron_secret: str | None = Header(default=None, alias="X-Cron-Secret"),
    db: Session = Depends(get_db_session),
):
    if not x_cron_secret or not hmac.compare_digest(x_cron_secret, settings.cron_secret):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Cron-Secret header.")

    cutoff = datetime.now(UTC) - timedelta(hours=settings.sla_reminder_hours)
    pending_cases = db.query(OnboardingCase).filter(OnboardingCase.status == "Pending").all()

    sent_cases: list[str] = []
    for case in pending_cases:
        updated = case.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=UTC)
        if updated > cutoff:
            continue
        if case.last_reminder_sent_at is not None:
            last_rem = case.last_reminder_sent_at
            if last_rem.tzinfo is None:
                last_rem = last_rem.replace(tzinfo=UTC)
            if last_rem > cutoff:
                continue

        if not case.versions:
            continue
        latest_ver = case.versions[-1]
        latest_run = case.runs[-1] if case.runs else None
        action_items = [
            f.get("summary")
            for f in (latest_run.deterministic_findings_json if latest_run else [])
            if f.get("severity") == "PENDING_TRIGGER" and f.get("summary")
        ]
        magic_tok = mint_resubmission_token(db, case.case_id)
        subj = f"Reminder: Complete Vendor Onboarding for {case.legal_name} ({case.case_id})"
        body = (
            f"Your vendor onboarding application for {case.legal_name} has been waiting for updates.\n\n"
            "Please review the pending items below and upload the corrected documents using your secure resubmission link."
        )
        html_b, text_b = build_email_content(
            email_type="vendor_sla_reminder",
            case_id=case.case_id,
            legal_name=case.legal_name,
            contact_name=latest_ver.form_payload_json.get("contact_name", "Vendor Team"),
            subject=subj,
            body_markdown=body,
            action_items=action_items,
            magic_token=magic_tok,
            attempt_num=case.resubmission_count + 1,
            max_attempts=settings.max_resubmissions,
        )
        await dispatch_email(
            db=db,
            case_id=case.case_id,
            run_id=latest_run.run_id if latest_run else None,
            intended_recipient=case.contact_email,
            email_type="vendor_sla_reminder",
            subject=subj,
            html_body=html_b,
            text_body=text_b,
        )
        case.last_reminder_sent_at = utcnow()
        db.commit()
        sent_cases.append(case.case_id)

    return {"reminders_sent": len(sent_cases), "case_ids": sent_cases}


@router.post("/demo/reset")
def reset_demo_workspace(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db_session),
):
    if not settings.enable_demo_tools:
        raise HTTPException(status_code=403, detail="Demo tools are disabled in this environment.")

    db.query(EmailDelivery).delete()
    db.query(ResubmissionToken).delete()
    db.query(AuditEvent).delete()
    db.query(ValidationRun).delete()
    db.query(UploadedDocument).delete()
    db.query(SubmissionVersion).delete()
    db.query(OnboardingCase).delete()
    db.query(WebhookDelivery).delete()

    seed_codes = {v["vendor_code"] for v in SEED_VENDORS}
    db.query(VendorMasterRegistry).filter(
        ~VendorMasterRegistry.vendor_code.in_(seed_codes)
    ).delete(synchronize_session=False)
    db.commit()

    seed_reference_data(db)
    return {"status": "reset_complete"}
