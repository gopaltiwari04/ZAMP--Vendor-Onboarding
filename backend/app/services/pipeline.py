from datetime import UTC, date, datetime, timedelta
import uuid
from sqlalchemy.orm import Session

from app.ai.base import AIProvider
from app.auth.security import mint_resubmission_token
from app.config import settings
from app.logging_config import logger
from app.models import (
    AuditEvent,
    OnboardingCase,
    SubmissionVersion,
    UploadedDocument,
    ValidationRun,
    VendorMasterRegistry,
    utcnow,
)
from app.schemas import (
    AIReasoningResult,
    ExtractedDocumentData,
    GateFinding,
    VendorFormInput,
)
from app.services.email_service import build_email_content, dispatch_email
from app.services.event_bus import event_bus, serialize_audit_event
from app.services.state_machine import transition_case_state
from app.services.webhook_service import dispatch_webhooks_for_event
from app.storage import LocalFileStorage
from app.validators.banking import normalize_alnum
from app.validators.deterministic_gates import decide_final_outcome, run_deterministic_gates
from app.validators.name_normalizer import normalize_entity_name
from app.validators.tax_ids import normalize_tax_id


def compute_submission_diff(
    prev_form: dict,
    new_form: dict,
    prev_docs: list[UploadedDocument],
    new_docs_meta: list[dict],
) -> tuple[dict, list[str]]:
    """Compute field and file-hash diff between resubmission and prior version."""
    field_changes: dict[str, dict] = {}
    all_keys = sorted(set(prev_form.keys()) | set(new_form.keys()))
    for k in all_keys:
        if prev_form.get(k) != new_form.get(k):
            field_changes[k] = {"from": prev_form.get(k), "to": new_form.get(k)}

    prev_by_slot = {d.slot_name: d.sha256_hash for d in prev_docs}
    doc_changes: dict[str, dict] = {}
    unchanged_slots: list[str] = []
    for meta in new_docs_meta:
        slot = meta["slot_name"]
        new_hash = meta["sha256_hash"]
        old_hash = prev_by_slot.get(slot)
        if old_hash != new_hash:
            doc_changes[slot] = {
                "from_hash": old_hash,
                "to_hash": new_hash,
                "filename": meta["filename"],
            }
        else:
            unchanged_slots.append(slot)

    return {"field_changes": field_changes, "document_changes": doc_changes}, unchanged_slots


async def _emit_event(
    db: Session,
    case_id: str,
    run_id: str,
    event_type: str,
    stage: str,
    actor: str,
    message: str,
    from_state: str | None = None,
    to_state: str | None = None,
    details: dict | None = None,
) -> AuditEvent:
    ev = AuditEvent(
        case_id=case_id,
        run_id=run_id,
        event_type=event_type,
        stage=stage,
        from_state=from_state,
        to_state=to_state,
        actor=actor,
        message=message,
        details_json=details or {},
    )
    db.add(ev)
    db.commit()
    db.refresh(ev)
    await event_bus.publish(run_id, serialize_audit_event(ev))
    return ev


def _next_vendor_code(db: Session) -> str:
    count = db.query(VendorMasterRegistry).count() + 1
    year = datetime.now(UTC).year
    return f"VND-{year}-{count:04d}-{uuid.uuid4().hex[:4].upper()}"


def _read_doc_bytes(store: LocalFileStorage, doc: UploadedDocument) -> bytes:
    return store.read_document_bytes(
        storage_provider=doc.storage_provider,
        storage_key=doc.storage_key,
        storage_path=doc.storage_path,
        file_bytes_fallback=doc.file_bytes,
    )


def recover_stale_runs(db: Session) -> int:
    """Recover runs left stuck in 'running' past stale_run_timeout_seconds on server restart."""
    cutoff = datetime.now(UTC) - timedelta(seconds=settings.stale_run_timeout_seconds)
    stale_runs = db.query(ValidationRun).filter(ValidationRun.status == "running").all()
    recovered = 0
    for run in stale_runs:
        started = run.started_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        if started < cutoff:
            run.status = "failed"
            run.error_message = "Run interrupted by server restart or execution timeout."
            run.completed_at = utcnow()
            db.add(
                AuditEvent(
                    case_id=run.case_id,
                    run_id=run.run_id,
                    event_type="run_failed",
                    stage="intake",
                    actor="system",
                    message=run.error_message,
                    details_json={"recovered_on_startup": True},
                )
            )
            recovered += 1
    if recovered:
        db.commit()
        logger.warning("Recovered stale running validation runs", extra={"extra_data": {"count": recovered}})
    return recovered


async def execute_validation_run(
    run_id: str,
    db_factory,
    ai_provider: AIProvider,
    storage: LocalFileStorage | None = None,
    eval_date: date | None = None,
    unchanged_failed_slots: list[str] | None = None,
    password_protected_slots: list[str] | None = None,
) -> None:
    """Execute Stages 1-6 end-to-end for a ValidationRun, dispatch email & webhooks, and stream events."""
    store = storage or LocalFileStorage()
    db: Session = db_factory()
    current_stage = "intake"
    protected_set = set(password_protected_slots or [])

    try:
        run = db.get(ValidationRun, run_id)
        if not run:
            return
        case = db.get(OnboardingCase, run.case_id)
        version = db.get(SubmissionVersion, run.version_id)
        if not case or not version:
            return
        docs = (
            db.query(UploadedDocument)
            .filter(UploadedDocument.version_id == version.version_id)
            .all()
        )
        form = VendorFormInput.model_validate(version.form_payload_json)

        # --- Stage 1: Intake & State Transition -> Validating ---
        prev_state = transition_case_state(case, "Validating")
        db.commit()
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="state_changed",
            stage="intake",
            from_state=prev_state,
            to_state="Validating",
            actor="system",
            message=f"Case {case.case_id} (v{version.version_number}) transitioned {prev_state} -> Validating.",
            details={
                "version_number": version.version_number,
                "document_count": len(docs),
                "hashes": {d.slot_name: d.sha256_hash for d in docs},
                "submission_channel": case.submission_channel,
            },
        )

        # --- Stage 2: Multimodal Classification & Extraction (Gemini) ---
        current_stage = "extraction"
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="stage_started",
            stage="extraction",
            actor="gemini_extractor",
            message=f"Starting multimodal classification & field extraction for {len(docs)} documents.",
        )

        extracted_by_doc_id: dict[str, ExtractedDocumentData] = {}
        ai_target_docs: list[UploadedDocument] = []

        for doc in docs:
            if doc.slot_name in protected_set or "password_protected_pdf" in (doc.visual_anomaly_flags_json or []):
                extracted_by_doc_id[doc.doc_id] = ExtractedDocumentData(
                    slot_name=doc.slot_name,
                    classified_type="UNREADABLE",
                    legibility_score=0.0,
                    visual_anomaly_flags=["password_protected_pdf"],
                    extraction_notes="Uploaded PDF is password-protected and cannot be decrypted.",
                )
            else:
                ai_target_docs.append(doc)

        if ai_target_docs:
            if len(ai_target_docs) > 1 and hasattr(ai_provider, "extract_documents_batch"):
                docs_input = [
                    {
                        "slot_name": d.slot_name,
                        "filename": d.filename,
                        "mime_type": d.mime_type,
                        "content": _read_doc_bytes(store, d),
                    }
                    for d in ai_target_docs
                ]
                batch_results = await ai_provider.extract_documents_batch(  # type: ignore[attr-defined]
                    docs_input=docs_input,
                    declared_jurisdiction=form.jurisdiction,
                )
                for d, ext in zip(ai_target_docs, batch_results, strict=True):
                    extracted_by_doc_id[d.doc_id] = ext
            else:
                for d in ai_target_docs:
                    content = _read_doc_bytes(store, d)
                    ext = await ai_provider.extract_document(
                        slot_name=d.slot_name,
                        filename=d.filename,
                        mime_type=d.mime_type,
                        content=content,
                        declared_jurisdiction=form.jurisdiction,
                    )
                    extracted_by_doc_id[d.doc_id] = ext

        extraction_model = getattr(ai_provider, "last_model_used", None)
        extracted_docs: list[ExtractedDocumentData] = []
        for doc in docs:
            ext = extracted_by_doc_id[doc.doc_id]
            doc.classified_type = ext.classified_type
            doc.legibility_score = ext.legibility_score
            doc.extracted_json = ext.model_dump(mode="json")
            doc.visual_anomaly_flags_json = list(ext.visual_anomaly_flags)
            db.commit()
            extracted_docs.append(ext)

            await _emit_event(
                db,
                case.case_id,
                run.run_id,
                event_type="doc_extracted",
                stage="extraction",
                actor="gemini_extractor",
                message=f"Extracted '{doc.slot_name}' ({doc.filename}) -> {ext.classified_type} (legibility={ext.legibility_score:.2f}).",
                details={
                    "doc_id": doc.doc_id,
                    "slot_name": doc.slot_name,
                    "classified_type": ext.classified_type,
                    "legibility_score": ext.legibility_score,
                    "visual_anomaly_flags": ext.visual_anomaly_flags,
                    "model_used": extraction_model,
                },
            )

        # --- Stage 3: Deterministic Rule Gates (G1-G6) ---
        current_stage = "deterministic_gates"
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="stage_started",
            stage="deterministic_gates",
            actor="rule_engine",
            message="Executing deterministic policy Gates G1-G6 (completeness, checksums, freshness, watchlist, duplicates).",
        )

        det_findings: list[GateFinding] = run_deterministic_gates(
            form=form,
            extracted_docs=extracted_docs,
            db=db,
            eval_date=eval_date,
            unchanged_slots=unchanged_failed_slots,
        )
        run.deterministic_findings_json = [f.model_dump(mode="json") for f in det_findings]
        db.commit()

        for gf in det_findings:
            await _emit_event(
                db,
                case.case_id,
                run.run_id,
                event_type="gate_evaluated",
                stage="deterministic_gates",
                actor="rule_engine",
                message=f"[{gf.gate_id}] {gf.severity}: {gf.summary}",
                details=gf.model_dump(mode="json"),
            )

        # --- Stage 4: AI Semantic & Forensic Reasoning (Gemini) ---
        current_stage = "ai_reasoning"
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="stage_started",
            stage="ai_reasoning",
            actor="gemini_reasoner",
            message="Running semantic entity name equivalence (Tiers 1-4) and cross-document forensic consistency checks.",
        )

        ai_reasoning: AIReasoningResult = await ai_provider.evaluate_reasoning(
            form=form,
            extracted_docs=extracted_docs,
            deterministic_findings=det_findings,
        )
        run.ai_reasoning_json = ai_reasoning.model_dump(mode="json")
        run.ai_summary = ai_reasoning.reasoning_summary
        db.commit()

        reasoning_model = getattr(ai_provider, "last_model_used", None)
        reasoning_details = ai_reasoning.model_dump(mode="json")
        if reasoning_model:
            reasoning_details["model_used"] = reasoning_model
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="ai_reasoning_completed",
            stage="ai_reasoning",
            actor="gemini_reasoner",
            message=f"Entity name verdict: {ai_reasoning.name_match_verdict} ({ai_reasoning.name_match_confidence:.2f}).",
            details=reasoning_details,
        )

        # --- Stage 5: Deterministic Decision Precedence Engine ---
        current_stage = "decision"
        final_decision, all_findings = decide_final_outcome(
            deterministic_findings=det_findings,
            ai_reasoning=ai_reasoning,
            resubmission_count=case.resubmission_count,
        )
        run.deterministic_findings_json = [f.model_dump(mode="json") for f in all_findings]
        run.final_decision = final_decision

        prev_case_state = transition_case_state(case, final_decision)  # type: ignore[arg-type]
        case.review_source = "auto"
        vendor_code: str | None = None
        if final_decision == "Approved":
            vendor_code = _next_vendor_code(db)
            case.vendor_code = vendor_code
            db.add(
                VendorMasterRegistry(
                    vendor_code=vendor_code,
                    case_id=case.case_id,
                    legal_name=form.legal_name,
                    normalized_legal_name=normalize_entity_name(form.legal_name),
                    jurisdiction=form.jurisdiction.upper(),
                    tax_id=normalize_tax_id(form.tax_id),
                    bank_routing_code=normalize_alnum(form.bank_routing_code),
                    bank_account_number=None if form.jurisdiction.upper() == "EU" else normalize_alnum(form.bank_account_number),
                    iban=normalize_alnum(form.bank_account_number) if form.jurisdiction.upper() == "EU" else None,
                    status="Active",
                )
            )
        db.commit()

        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="decision_made",
            stage="decision",
            from_state=prev_case_state,
            to_state=final_decision,
            actor="decision_engine",
            message=(
                f"Final decision: {final_decision}"
                + (f" (Vendor Master assigned: {vendor_code})" if vendor_code else "")
            ),
            details={
                "final_decision": final_decision,
                "vendor_code": vendor_code,
                "reject_triggers": [f.code for f in all_findings if f.severity == "REJECT_TRIGGER"],
                "pending_triggers": [f.code for f in all_findings if f.severity == "PENDING_TRIGGER"],
                "warnings": [f.code for f in all_findings if f.severity == "WARN"],
            },
        )

        # --- Stage 6: Outbound Communications, Magic Link & Real Email/Webhooks ---
        current_stage = "outbound_comms"
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="stage_started",
            stage="outbound_comms",
            actor="gemini_comms",
            message=f"Drafting outbound {final_decision} communication package.",
        )

        magic_token: str | None = None
        if final_decision == "Pending":
            magic_token = mint_resubmission_token(db, case.case_id)

        comms = await ai_provider.draft_communications(
            case_id=case.case_id,
            version_number=version.version_number,
            resubmission_count=case.resubmission_count,
            max_resubmissions=settings.max_resubmissions,
            final_decision=final_decision,
            vendor_code=vendor_code,
            form=form,
            all_findings=all_findings,
            ai_reasoning=ai_reasoning,
        )
        run.outbound_vendor_email_json = comms.vendor_email.model_dump(mode="json")
        run.internal_alert_json = comms.internal_alert.model_dump(mode="json") if comms.internal_alert else None
        run.status = "completed"
        run.completed_at = utcnow()
        db.commit()

        email_type_map = {
            "Approved": "vendor_approved",
            "Pending": "vendor_pending",
            "Rejected": "vendor_rejected",
        }
        email_type = email_type_map[final_decision]
        staging_notice = (
            f"Staging Override: Intended recipient was {form.contact_email}"
            if settings.email_override_to.strip()
            else None
        )
        html_body, text_body = build_email_content(
            email_type=email_type,
            case_id=case.case_id,
            legal_name=form.legal_name,
            contact_name=form.contact_name,
            subject=comms.vendor_email.subject,
            body_markdown=comms.vendor_email.body_markdown,
            action_items=comms.vendor_email.action_items,
            vendor_code=vendor_code,
            magic_token=magic_token,
            attempt_num=case.resubmission_count + 1,
            max_attempts=settings.max_resubmissions,
            staging_notice=staging_notice,
        )
        vendor_delivery = await dispatch_email(
            db=db,
            case_id=case.case_id,
            run_id=run.run_id,
            intended_recipient=form.contact_email,
            email_type=email_type,
            subject=comms.vendor_email.subject,
            html_body=html_body,
            text_body=text_body,
        )

        if final_decision == "Rejected" and comms.internal_alert is not None:
            alert_html, alert_text = build_email_content(
                email_type="internal_compliance_alert",
                case_id=case.case_id,
                legal_name=form.legal_name,
                contact_name="Compliance Team",
                subject=comms.internal_alert.subject,
                body_markdown=(
                    f"{comms.internal_alert.forensic_summary}\n\n"
                    f"Recommended Action: {comms.internal_alert.recommended_action}"
                ),
                trigger_codes=comms.internal_alert.trigger_codes,
                staging_notice=(
                    f"Staging Override: Intended compliance alert was {settings.compliance_alert_email}"
                    if settings.email_override_to.strip()
                    else None
                ),
            )
            await dispatch_email(
                db=db,
                case_id=case.case_id,
                run_id=run.run_id,
                intended_recipient=settings.compliance_alert_email,
                email_type="internal_compliance_alert",
                subject=comms.internal_alert.subject,
                html_body=alert_html,
                text_body=alert_text,
            )

        webhook_event = f"case.{final_decision.lower()}"
        await dispatch_webhooks_for_event(
            db=db,
            event_type=webhook_event,
            case_id=case.case_id,
            payload={
                "event": webhook_event,
                "case_id": case.case_id,
                "version_number": version.version_number,
                "legal_name": form.legal_name,
                "jurisdiction": form.jurisdiction,
                "decision": final_decision,
                "vendor_code": vendor_code,
            },
        )

        model_used = getattr(ai_provider, "last_model_used", None)
        fallback_history = getattr(ai_provider, "fallback_history", [])
        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="comms_drafted",
            stage="outbound_comms",
            actor="gemini_comms",
            message=f"Outbound vendor email ({vendor_delivery.status} via {vendor_delivery.provider}): '{comms.vendor_email.subject}'.",
            details={
                "email_subject": comms.vendor_email.subject,
                "email_status": vendor_delivery.status,
                "email_provider": vendor_delivery.provider,
                "action_items_count": len(comms.vendor_email.action_items),
                "has_internal_alert": comms.internal_alert is not None,
                "model_used": model_used,
            },
        )

        await _emit_event(
            db,
            case.case_id,
            run.run_id,
            event_type="run_completed",
            stage="outbound_comms",
            actor="system",
            message=(
                f"Validation run {run.run_id} completed with status '{final_decision}'."
                + (f" (AI model: {model_used})" if model_used else "")
            ),
            details={
                "final_decision": final_decision,
                "vendor_code": vendor_code,
                "model_used": model_used,
                "fallback_history": fallback_history,
            },
        )

    except Exception as exc:
        db.rollback()
        run = db.get(ValidationRun, run_id)
        if run:
            run.status = "failed"
            run.error_message = str(exc)
            run.completed_at = utcnow()
            db.commit()
            await _emit_event(
                db,
                run.case_id,
                run.run_id,
                event_type="run_failed",
                stage=current_stage,
                actor="system",
                message=f"Validation run failed during '{current_stage}': {exc}",
                details={"error": str(exc), "failed_stage": current_stage},
            )
    finally:
        await event_bus.close_run(run_id)
        db.close()
