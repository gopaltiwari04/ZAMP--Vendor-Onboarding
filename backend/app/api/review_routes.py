import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.auth.dependencies import get_db_session, require_ops_user
from app.auth.security import mint_resubmission_token
from app.config import settings
from app.models import (
    AuditEvent,
    OnboardingCase,
    ResubmissionToken,
    User,
    VendorMasterRegistry,
    utcnow,
)
from app.schemas import EmailDeliveryOut, RevealedPIIOut, ReviewActionRequest
from app.services.email_service import build_email_content, dispatch_email
from app.services.pipeline import _next_vendor_code
from app.services.webhook_service import dispatch_webhooks_for_event
from app.validators.banking import normalize_alnum
from app.validators.name_normalizer import normalize_entity_name
from app.validators.tax_ids import normalize_tax_id


router = APIRouter(prefix="/api/cases", tags=["compliance-review"])


@router.post("/{case_id}/review")
async def review_case(
    case_id: str,
    payload: ReviewActionRequest,
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")

    rationale = payload.rationale.strip()
    if not rationale:
        raise HTTPException(status_code=400, detail="A non-empty rationale is required.")

    latest_ver = case.versions[-1]
    latest_run = case.runs[-1] if case.runs else None
    run_id = latest_run.run_id if latest_run else "MANUAL"
    form_raw = latest_ver.form_payload_json
    prev_status = case.status

    if payload.action == "add_note":
        ev = AuditEvent(
            case_id=case.case_id,
            run_id=run_id,
            event_type="compliance_note",
            stage="review",
            from_state=prev_status,
            to_state=prev_status,
            actor=f"{user.email} ({user.role})",
            message=rationale,
            details_json={"action": "add_note", "rationale": rationale, "reviewer_role": user.role},
        )
        db.add(ev)
        db.commit()
        return {"status": case.status, "action": "add_note", "case_id": case.case_id}

    if case.status in {"Submitted", "Validating", "Resubmitted"}:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot perform manual override while case is actively '{case.status}'.",
        )

    if payload.action == "manual_approve":
        case.status = "Approved"
        case.review_source = "manual"
        case.reviewed_by_email = user.email
        case.reviewed_at = utcnow()
        if not case.vendor_code:
            case.vendor_code = _next_vendor_code(db)
            db.add(
                VendorMasterRegistry(
                    vendor_code=case.vendor_code,
                    case_id=case.case_id,
                    legal_name=form_raw["legal_name"],
                    normalized_legal_name=normalize_entity_name(form_raw["legal_name"]),
                    jurisdiction=form_raw["jurisdiction"].upper(),
                    tax_id=normalize_tax_id(form_raw.get("tax_id")),
                    bank_routing_code=normalize_alnum(form_raw.get("bank_routing_code")),
                    bank_account_number=None
                    if form_raw["jurisdiction"].upper() == "EU"
                    else normalize_alnum(form_raw.get("bank_account_number")),
                    iban=normalize_alnum(form_raw.get("bank_account_number"))
                    if form_raw["jurisdiction"].upper() == "EU"
                    else None,
                    status="Active",
                )
            )
        # Revoke any open resubmission tokens
        db.query(ResubmissionToken).filter(
            ResubmissionToken.case_id == case.case_id,
            ResubmissionToken.revoked.is_(False),
        ).update({"revoked": True})

        db.add(
            AuditEvent(
                case_id=case.case_id,
                run_id=run_id,
                event_type="manual_review",
                stage="review",
                from_state=prev_status,
                to_state="Approved",
                actor=f"{user.email} ({user.role})",
                message=f"Manually approved by {user.email}: {rationale}",
                details_json={"action": "manual_approve", "rationale": rationale, "vendor_code": case.vendor_code},
            )
        )
        db.commit()

        subj = f"Vendor Onboarding Approved — {case.legal_name} ({case.vendor_code})"
        body = (
            f"Your vendor onboarding application for {case.legal_name} has been reviewed and approved.\n\n"
            f"Assigned Vendor Master Code: {case.vendor_code}\n\n"
            f"Reviewer Note: {rationale}"
        )
        html_b, text_b = build_email_content(
            email_type="vendor_approved",
            case_id=case.case_id,
            legal_name=case.legal_name,
            contact_name=form_raw.get("contact_name", "Vendor Team"),
            subject=subj,
            body_markdown=body,
            vendor_code=case.vendor_code,
        )
        await dispatch_email(
            db, case.case_id, run_id, case.contact_email, "vendor_approved", subj, html_b, text_b
        )
        await dispatch_webhooks_for_event(
            db,
            "case.approved",
            case.case_id,
            {
                "event": "case.approved",
                "case_id": case.case_id,
                "review_source": "manual",
                "reviewed_by": user.email,
                "vendor_code": case.vendor_code,
            },
        )
        return {"status": "Approved", "vendor_code": case.vendor_code, "review_source": "manual"}

    if payload.action == "request_clarification":
        case.status = "Pending"
        case.review_source = "manual"
        case.reviewed_by_email = user.email
        case.reviewed_at = utcnow()
        db.commit()

        magic_tok = mint_resubmission_token(db, case.case_id)
        db.add(
            AuditEvent(
                case_id=case.case_id,
                run_id=run_id,
                event_type="manual_review",
                stage="review",
                from_state=prev_status,
                to_state="Pending",
                actor=f"{user.email} ({user.role})",
                message=f"Clarification requested by {user.email}: {rationale}",
                details_json={"action": "request_clarification", "rationale": rationale},
            )
        )
        db.commit()

        subj = f"Action Required: Clarification Needed for {case.legal_name} ({case.case_id})"
        body = (
            f"Our compliance team reviewed your onboarding submission for {case.legal_name} and requested additional clarification:\n\n"
            f"{rationale}\n\nPlease use the link below to update your submission."
        )
        html_b, text_b = build_email_content(
            email_type="vendor_pending",
            case_id=case.case_id,
            legal_name=case.legal_name,
            contact_name=form_raw.get("contact_name", "Vendor Team"),
            subject=subj,
            body_markdown=body,
            action_items=[rationale],
            magic_token=magic_tok,
            attempt_num=case.resubmission_count + 1,
            max_attempts=settings.max_resubmissions,
        )
        await dispatch_email(
            db, case.case_id, run_id, case.contact_email, "vendor_pending", subj, html_b, text_b
        )
        await dispatch_webhooks_for_event(
            db,
            "case.pending",
            case.case_id,
            {
                "event": "case.pending",
                "case_id": case.case_id,
                "review_source": "manual",
                "reviewed_by": user.email,
            },
        )
        return {"status": "Pending", "review_source": "manual"}

    if payload.action == "confirm_reject":
        case.status = "Rejected"
        case.review_source = "manual"
        case.reviewed_by_email = user.email
        case.reviewed_at = utcnow()
        db.query(ResubmissionToken).filter(
            ResubmissionToken.case_id == case.case_id,
            ResubmissionToken.revoked.is_(False),
        ).update({"revoked": True})

        db.add(
            AuditEvent(
                case_id=case.case_id,
                run_id=run_id,
                event_type="manual_review",
                stage="review",
                from_state=prev_status,
                to_state="Rejected",
                actor=f"{user.email} ({user.role})",
                message=f"Rejection confirmed by {user.email}: {rationale}",
                details_json={"action": "confirm_reject", "rationale": rationale},
            )
        )
        db.commit()

        subj = f"Vendor Onboarding Status Update ({case.case_id})"
        body = (
            "After compliance and verification review, we are unable to approve this vendor onboarding "
            "application under our vendor risk and compliance policy."
        )
        html_b, text_b = build_email_content(
            email_type="vendor_rejected",
            case_id=case.case_id,
            legal_name=case.legal_name,
            contact_name=form_raw.get("contact_name", "Vendor Team"),
            subject=subj,
            body_markdown=body,
        )
        await dispatch_email(
            db, case.case_id, run_id, case.contact_email, "vendor_rejected", subj, html_b, text_b
        )
        await dispatch_webhooks_for_event(
            db,
            "case.rejected",
            case.case_id,
            {
                "event": "case.rejected",
                "case_id": case.case_id,
                "review_source": "manual",
                "reviewed_by": user.email,
            },
        )
        return {"status": "Rejected", "review_source": "manual"}

    raise HTTPException(status_code=400, detail="Unsupported review action.")


@router.post("/{case_id}/reveal-pii", response_model=RevealedPIIOut)
def reveal_sensitive_pii(
    case_id: str,
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")

    latest_ver = case.versions[-1]
    latest_run = case.runs[-1] if case.runs else None
    form = latest_ver.form_payload_json

    db.add(
        AuditEvent(
            case_id=case.case_id,
            run_id=latest_run.run_id if latest_run else "SYSTEM",
            event_type="pii_viewed",
            stage="security",
            from_state=case.status,
            to_state=case.status,
            actor=user.email,
            message=f"Sensitive PII unmasked for {case.case_id} (v{latest_ver.version_number}) by {user.email}.",
            details_json={"version_number": latest_ver.version_number, "role": user.role},
        )
    )
    db.commit()

    docs_ext: dict[str, dict] = {}
    for d in latest_ver.documents:
        if d.extracted_json:
            docs_ext[d.slot_name] = d.extracted_json

    return RevealedPIIOut(
        case_id=case.case_id,
        tax_id=form.get("tax_id"),
        secondary_tax_id=form.get("secondary_tax_id"),
        bank_routing_code=form.get("bank_routing_code"),
        bank_account_number=form.get("bank_account_number"),
        iban=form.get("bank_account_number") if case.declared_jurisdiction == "EU" else None,
        documents_extracted=docs_ext,
    )


@router.post("/{case_id}/emails/resend", response_model=EmailDeliveryOut)
async def resend_vendor_email(
    case_id: str,
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")
    latest_run = case.runs[-1] if case.runs else None
    if not latest_run or not latest_run.outbound_vendor_email_json:
        raise HTTPException(status_code=400, detail="No outbound email draft exists for this case.")

    draft = latest_run.outbound_vendor_email_json
    latest_ver = case.versions[-1]
    form_raw = latest_ver.form_payload_json
    email_type = {
        "Approved": "vendor_approved",
        "Pending": "vendor_pending",
        "Rejected": "vendor_rejected",
    }.get(case.status, "vendor_pending")

    magic_tok = mint_resubmission_token(db, case.case_id) if case.status == "Pending" else None
    html_b, text_b = build_email_content(
        email_type=email_type,
        case_id=case.case_id,
        legal_name=case.legal_name,
        contact_name=form_raw.get("contact_name", "Vendor Team"),
        subject=draft["subject"],
        body_markdown=draft["body_markdown"],
        action_items=draft.get("action_items", []),
        vendor_code=case.vendor_code,
        magic_token=magic_tok,
        attempt_num=case.resubmission_count + 1,
        max_attempts=settings.max_resubmissions,
    )
    delivery = await dispatch_email(
        db=db,
        case_id=case.case_id,
        run_id=latest_run.run_id,
        intended_recipient=case.contact_email,
        email_type=email_type,
        subject=draft["subject"],
        html_body=html_b,
        text_body=text_b,
    )
    db.add(
        AuditEvent(
            case_id=case.case_id,
            run_id=latest_run.run_id,
            event_type="email_resent",
            stage="outbound_comms",
            actor=user.email,
            message=f"Email resent by {user.email} ({delivery.status} via {delivery.provider}).",
            details_json={"delivery_id": delivery.id, "provider": delivery.provider},
        )
    )
    db.commit()
    return EmailDeliveryOut(
        id=delivery.id,
        case_id=delivery.case_id,
        run_id=delivery.run_id,
        recipient=delivery.recipient,
        intended_recipient=delivery.intended_recipient,
        email_type=delivery.email_type,
        subject=delivery.subject,
        provider=delivery.provider,
        provider_message_id=delivery.provider_message_id,
        status=delivery.status,
        error_message=delivery.error_message,
        sent_at=delivery.sent_at,
    )


@router.get("/{case_id}/export")
def export_case_audit_packet(
    case_id: str,
    user: User = Depends(require_ops_user),
    db: Session = Depends(get_db_session),
):
    case = db.get(OnboardingCase, case_id)
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")

    packet = {
        "exported_by": user.email,
        "exported_at": utcnow().isoformat(),
        "case": {
            "case_id": case.case_id,
            "status": case.status,
            "legal_name": case.legal_name,
            "trade_name": case.trade_name,
            "entity_type": case.entity_type,
            "declared_jurisdiction": case.declared_jurisdiction,
            "vendor_code": case.vendor_code,
            "submission_channel": case.submission_channel,
            "review_source": case.review_source,
            "reviewed_by_email": case.reviewed_by_email,
            "reviewed_at": case.reviewed_at.isoformat() if case.reviewed_at else None,
        },
        "versions": [
            {
                "version_number": v.version_number,
                "submitted_at": v.submitted_at.isoformat(),
                "form_payload": v.form_payload_json,
                "diff_from_previous": v.diff_from_previous_json,
                "documents": [
                    {
                        "doc_id": d.doc_id,
                        "slot_name": d.slot_name,
                        "filename": d.filename,
                        "sha256_hash": d.sha256_hash,
                        "classified_type": d.classified_type,
                        "legibility_score": d.legibility_score,
                        "extracted": d.extracted_json,
                    }
                    for d in v.documents
                ],
            }
            for v in case.versions
        ],
        "runs": [
            {
                "run_id": r.run_id,
                "status": r.status,
                "final_decision": r.final_decision,
                "findings": r.deterministic_findings_json,
                "ai_reasoning": r.ai_reasoning_json,
                "ai_summary": r.ai_summary,
                "outbound_email": r.outbound_vendor_email_json,
                "internal_alert": r.internal_alert_json,
            }
            for r in case.runs
        ],
        "email_deliveries": [
            {
                "id": ed.id,
                "recipient": ed.recipient,
                "email_type": ed.email_type,
                "subject": ed.subject,
                "provider": ed.provider,
                "status": ed.status,
                "sent_at": ed.sent_at.isoformat(),
            }
            for ed in case.email_deliveries
        ],
        "audit_events": [
            {
                "event_id": e.event_id,
                "timestamp": e.timestamp.isoformat(),
                "stage": e.stage,
                "event_type": e.event_type,
                "actor": e.actor,
                "from_state": e.from_state,
                "to_state": e.to_state,
                "message": e.message,
                "details": e.details_json,
            }
            for e in case.audit_events
        ],
    }

    return Response(
        content=json.dumps(packet, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{case.case_id}_audit_packet.json"'},
    )
