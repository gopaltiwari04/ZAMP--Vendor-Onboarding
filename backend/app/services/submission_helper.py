import uuid
from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    AuditEvent,
    OnboardingCase,
    SubmissionVersion,
    UploadedDocument,
    ValidationRun,
)
from app.schemas import VendorFormInput
from app.services.doc_preprocessor import FileValidationError, preprocess_uploaded_document
from app.services.pipeline import compute_submission_diff
from app.services.state_machine import InvalidStateTransitionError, transition_case_state
from app.storage import LocalFileStorage


DOCUMENT_SLOTS = ("tax_doc", "bank_doc", "compliance_doc", "dba_doc")


async def process_and_save_uploads(
    uploads: list[tuple[str, UploadFile]],
    case_id: str,
    version_number: int,
    version_id: str,
    storage: LocalFileStorage,
) -> tuple[list[UploadedDocument], list[str], list[dict]]:
    """
    Preprocess (EXIF orient, resize, PDF encryption/page check), store in S3/local+DB,
    and return (UploadedDocument rows, password_protected_slots, doc_meta_for_diff).
    """
    saved_docs: list[UploadedDocument] = []
    protected_slots: list[str] = []
    docs_meta: list[dict] = []

    for slot_name, upload in uploads:
        raw_content = await upload.read()
        fname = upload.filename or f"{slot_name}.pdf"
        try:
            prep = preprocess_uploaded_document(raw_content, fname, upload.content_type)
        except FileValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
        provider, storage_key, storage_path = storage.save_document(
            case_id=case_id,
            version_number=version_number,
            doc_id=doc_id,
            filename=fname,
            content=prep.content,
            mime_type=prep.mime_type,
        )
        flags = ["password_protected_pdf"] if prep.password_protected else []
        if prep.password_protected:
            protected_slots.append(slot_name)

        doc_row = UploadedDocument(
            doc_id=doc_id,
            version_id=version_id,
            slot_name=slot_name,
            filename=fname,
            mime_type=prep.mime_type,
            file_size_bytes=len(prep.content),
            sha256_hash=prep.sha256_hash,
            storage_provider=provider,
            storage_key=storage_key,
            storage_path=storage_path,
            file_bytes=prep.content,
            visual_anomaly_flags_json=flags,
        )
        saved_docs.append(doc_row)
        docs_meta.append(
            {
                "slot_name": slot_name,
                "sha256_hash": prep.sha256_hash,
                "filename": fname,
            }
        )

    return saved_docs, protected_slots, docs_meta


async def create_initial_case_records(
    db: Session,
    form: VendorFormInput,
    uploads: list[tuple[str, UploadFile]],
    storage: LocalFileStorage,
    submission_channel: str,
    actor_label: str,
) -> tuple[OnboardingCase, ValidationRun, list[str]]:
    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"
    version_id = f"VER-{uuid.uuid4().hex[:10].upper()}"
    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

    saved_docs, protected_slots, _ = await process_and_save_uploads(
        uploads=uploads,
        case_id=case_id,
        version_number=1,
        version_id=version_id,
        storage=storage,
    )

    case = OnboardingCase(
        case_id=case_id,
        status="Submitted",
        current_version=1,
        resubmission_count=0,
        declared_jurisdiction=form.jurisdiction.upper(),
        eu_country_code=form.eu_country_code.upper() if form.eu_country_code else None,
        legal_name=form.legal_name,
        trade_name=form.trade_name,
        entity_type=form.entity_type,
        contact_email=form.contact_email,
        submission_channel=submission_channel,
        review_source="auto",
    )
    version = SubmissionVersion(
        version_id=version_id,
        case_id=case_id,
        version_number=1,
        form_payload_json=form.model_dump(mode="json", exclude={"website_hp"}),
        diff_from_previous_json=None,
    )
    run = ValidationRun(
        run_id=run_id,
        case_id=case_id,
        version_id=version_id,
        status="running",
    )
    intake_event = AuditEvent(
        case_id=case_id,
        run_id=run_id,
        event_type="state_changed",
        stage="intake",
        from_state=None,
        to_state="Submitted",
        actor=actor_label,
        message=f"Vendor submission received for '{form.legal_name}' via {submission_channel} ({len(saved_docs)} document(s)).",
        details_json={"version_number": 1, "slots": [d.slot_name for d in saved_docs]},
    )

    db.add(case)
    db.flush()
    db.add(version)
    db.flush()
    db.add_all(saved_docs)
    db.add(run)
    db.flush()
    db.add(intake_event)
    db.commit()
    return case, run, protected_slots


async def create_resubmission_records(
    db: Session,
    case: OnboardingCase,
    form: VendorFormInput,
    uploaded_map: dict[str, UploadFile],
    storage: LocalFileStorage,
    actor_label: str,
) -> tuple[SubmissionVersion, ValidationRun, list[str], list[str]]:
    try:
        prev_state = transition_case_state(case, "Resubmitted")
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    prev_version = case.versions[-1]
    prev_docs = list(prev_version.documents)
    prev_docs_by_slot = {d.slot_name: d for d in prev_docs}

    new_version_num = case.current_version + 1
    case.current_version = new_version_num
    case.resubmission_count += 1
    case.legal_name = form.legal_name
    case.trade_name = form.trade_name
    case.declared_jurisdiction = form.jurisdiction.upper()
    case.eu_country_code = form.eu_country_code.upper() if form.eu_country_code else None
    case.entity_type = form.entity_type
    case.contact_email = form.contact_email

    version_id = f"VER-{uuid.uuid4().hex[:10].upper()}"
    run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

    uploaded_pairs = [(slot, uploaded_map[slot]) for slot in sorted(uploaded_map.keys())]
    new_uploaded_docs, protected_slots, new_docs_meta = await process_and_save_uploads(
        uploads=uploaded_pairs,
        case_id=case.case_id,
        version_number=new_version_num,
        version_id=version_id,
        storage=storage,
    )

    new_docs = list(new_uploaded_docs)
    for slot_name, prev_doc in prev_docs_by_slot.items():
        if slot_name not in uploaded_map:
            doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
            doc_row = UploadedDocument(
                doc_id=doc_id,
                version_id=version_id,
                slot_name=slot_name,
                filename=prev_doc.filename,
                mime_type=prev_doc.mime_type,
                file_size_bytes=prev_doc.file_size_bytes,
                sha256_hash=prev_doc.sha256_hash,
                storage_provider=prev_doc.storage_provider,
                storage_key=prev_doc.storage_key,
                storage_path=prev_doc.storage_path,
                file_bytes=prev_doc.file_bytes,
                visual_anomaly_flags_json=prev_doc.visual_anomaly_flags_json or [],
            )
            new_docs.append(doc_row)
            new_docs_meta.append(
                {
                    "slot_name": slot_name,
                    "sha256_hash": prev_doc.sha256_hash,
                    "filename": prev_doc.filename,
                }
            )
            if "password_protected_pdf" in (prev_doc.visual_anomaly_flags_json or []):
                protected_slots.append(slot_name)

    diff_payload, unchanged_slots = compute_submission_diff(
        prev_form=prev_version.form_payload_json,
        new_form=form.model_dump(mode="json", exclude={"website_hp"}),
        prev_docs=prev_docs,
        new_docs_meta=new_docs_meta,
    )

    last_run = case.runs[-1] if case.runs else None
    previously_failed_slots: set[str] = set()
    if last_run and last_run.deterministic_findings_json:
        for gf in last_run.deterministic_findings_json:
            if gf.get("severity") == "PENDING_TRIGGER":
                field_ref = gf.get("field") or ""
                for slot in DOCUMENT_SLOTS:
                    if slot in field_ref:
                        previously_failed_slots.add(slot)
                if gf.get("code") == "STALE_OR_EXPIRED_DOCUMENT" and "bank_doc" in field_ref:
                    previously_failed_slots.add("bank_doc")

    unchanged_failed_slots = [s for s in unchanged_slots if s in previously_failed_slots]

    version = SubmissionVersion(
        version_id=version_id,
        case_id=case.case_id,
        version_number=new_version_num,
        form_payload_json=form.model_dump(mode="json", exclude={"website_hp"}),
        diff_from_previous_json=diff_payload,
    )
    run = ValidationRun(
        run_id=run_id,
        case_id=case.case_id,
        version_id=version_id,
        status="running",
    )
    resub_event = AuditEvent(
        case_id=case.case_id,
        run_id=run_id,
        event_type="state_changed",
        stage="intake",
        from_state=prev_state,
        to_state="Resubmitted",
        actor=actor_label,
        message=f"Vendor resubmission v{new_version_num} received (attempt {case.resubmission_count} of {settings.max_resubmissions}).",
        details_json={"diff": diff_payload, "unchanged_failed_slots": unchanged_failed_slots},
    )

    db.add(version)
    db.flush()
    db.add_all(new_docs)
    db.add(run)
    db.flush()
    db.add(resub_event)
    db.commit()
    return version, run, unchanged_failed_slots, protected_slots
