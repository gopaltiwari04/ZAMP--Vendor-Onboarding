import io
from pathlib import Path
import re
import pytest
from pypdf import PdfReader
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.auth.security import create_access_token
from app.database import Base
from app.main import create_app
from app.models import User
from app.schemas import (
    AIReasoningResult,
    CommsGenerationResult,
    ExtractedDocumentData,
    ExtractedFieldValue,
    GateFinding,
    InternalEscalationAlert,
    OutboundEmailDraft,
    VendorFormInput,
)
from app.seed import seed_default_admin, seed_reference_data
from app.storage import LocalFileStorage
from app.validators.name_normalizer import entity_similarity, normalize_entity_name


def _fv(val: str | None, conf: float = 0.96, quote: str | None = None) -> ExtractedFieldValue:
    if not val:
        return ExtractedFieldValue(value=None, confidence=0.0, evidence_quote=None)
    return ExtractedFieldValue(value=val, confidence=conf, evidence_quote=quote or val)


def _extract_pdf_lines(content: bytes) -> dict[str, str]:
    reader = PdfReader(io.BytesIO(content))
    raw = "\n".join((p.extract_text() or "") for p in reader.pages)
    fields: dict[str, str] = {"_raw": raw}
    for line in raw.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            fields[k.strip().lower()] = v.strip()
    return fields


class FixtureAwareFakeAIProvider:
    """
    Deterministic test AI provider that inspects real generated PDF text / PNG metadata
    so E2E integration tests exercise real file uploads, storage, gates, state transitions,
    and SSE streaming without requiring external network calls.
    """

    async def extract_document(
        self,
        slot_name: str,
        filename: str,
        mime_type: str,
        content: bytes,
        declared_jurisdiction: str,
    ) -> ExtractedDocumentData:
        if mime_type == "image/png":
            # Represents scanned PNG bank letter (Northstar Cloud Systems Inc.)
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="BANK_VERIFICATION_LETTER",
                legibility_score=0.78,
                visual_anomaly_flags=["rotated_scan", "blurry_scan"],
                legal_name=_fv("Northstar Cloud Systems Incorporated", 0.88),
                bank_account_holder_name=_fv("Northstar Cloud Systems Incorporated", 0.88),
                bank_name=_fv("SILICON VALLEY COMMERCIAL BANK", 0.90),
                bank_routing_code=_fv("021000021", 0.86, "ABA Routing Number: 021000021"),
                bank_account_number=_fv("7731902845", 0.87, "Account Number: 7731902845"),
                issue_date=_fv(self._recent_date_str(25), 0.85),
                address=_fv("500 Terry A Francois Blvd, San Francisco, CA 94158", 0.84),
                signature_present=True,
                signatory_name=_fv("M. Alvarez", 0.82),
            )

        fields = _extract_pdf_lines(content)
        raw = fields["_raw"]
        upper = raw.upper()

        if "NOT A BANK LETTER" in upper or "COMMERCIAL INVOICE" in upper:
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="INVOICE_WRONG_DOC",
                legibility_score=0.95,
                legal_name=_fv("BrightScale Logistics", 0.92),
                issue_date=_fv(fields.get("invoice date"), 0.94),
                extraction_notes="Document is a commercial invoice, not a bank verification letter.",
            )

        if "ASSUMED NAME CERTIFICATE" in upper or "DBA" in upper:
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="DBA_REGISTRATION",
                legibility_score=0.97,
                legal_name=_fv(fields.get("legal entity name"), 0.97),
                trade_name=_fv(fields.get("assumed / trade name (dba)"), 0.97),
                tax_id=_fv(fields.get("ein"), 0.96),
                issue_date=_fv(fields.get("filing date"), 0.95),
            )

        if "FORM GST REG-06" in upper:
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="GST_CERTIFICATE",
                legibility_score=0.98,
                legal_name=_fv(fields.get("legal name of business"), 0.98),
                entity_type_hint=_fv(fields.get("constitution of business"), 0.96),
                tax_id=_fv(fields.get("gstin"), 0.99),
                secondary_tax_id=_fv(fields.get("pan"), 0.98),
                registration_status=_fv(fields.get("registration status"), 0.97),
                issue_date=_fv(fields.get("date of issue"), 0.95),
                address=_fv(fields.get("principal place of business") or fields.get("address"), 0.95),
            )

        if "IRS FORM W-9" in upper:
            signed = "UNSIGNED" not in upper
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="IRS_W9",
                legibility_score=0.97,
                legal_name=_fv(fields.get("name (as shown on income tax return)"), 0.98),
                entity_type_hint=_fv(fields.get("federal tax classification"), 0.96),
                tax_id=_fv(fields.get("employer identification number (ein)"), 0.98),
                address=_fv(fields.get("address"), 0.95),
                issue_date=_fv(
                    (fields.get("issue / signature date") or fields.get("signature date")) or None,
                    0.94 if signed else 0.0,
                ),
                signature_present=signed,
                signatory_name=_fv(fields.get("signatory") if signed else None, 0.93 if signed else 0.0),
                visual_anomaly_flags=[] if signed else ["missing_signature"],
            )

        if "IBAN" in upper or "BANK" in upper:
            acct = fields.get("account number")
            iban = fields.get("iban")
            routing = fields.get("ifsc code") or fields.get("aba routing number") or fields.get("bic / swift")
            return ExtractedDocumentData(
                slot_name=slot_name,
                classified_type="BANK_VERIFICATION_LETTER",
                legibility_score=0.97,
                legal_name=_fv(fields.get("account holder name"), 0.97),
                bank_account_holder_name=_fv(fields.get("account holder name"), 0.97),
                bank_name=_fv(fields.get("bank name"), 0.96),
                bank_routing_code=_fv(routing, 0.98),
                bank_account_number=_fv(acct, 0.98),
                iban=_fv(iban, 0.98),
                issue_date=_fv(fields.get("issue date"), 0.96),
                address=_fv(fields.get("registered address") or fields.get("branch address") or fields.get("branch location"), 0.93),
                signature_present=True,
            )

        # Compliance / ISO / COI
        return ExtractedDocumentData(
            slot_name=slot_name,
            classified_type="INSURANCE_COI" if "ACORD" in upper else "COMPLIANCE_CERT",
            legibility_score=0.97,
            legal_name=_fv(
                fields.get("certified organization")
                or fields.get("insured legal name")
                or fields.get("certified entity"),
                0.97,
            ),
            tax_id=_fv(fields.get("registration / tax id") or fields.get("gstin"), 0.95),
            issue_date=_fv(fields.get("issue date") or fields.get("effective date"), 0.95),
            expiry_date=_fv(fields.get("expiry date") or fields.get("expiration date"), 0.97),
            address=_fv(fields.get("site address") or fields.get("address"), 0.93),
        )

    def _recent_date_str(self, days_ago: int) -> str:
        from datetime import date, timedelta

        return (date.today() - timedelta(days=days_ago)).isoformat()

    async def evaluate_reasoning(
        self,
        form: VendorFormInput,
        extracted_docs: list[ExtractedDocumentData],
        deterministic_findings: list[GateFinding],
    ) -> AIReasoningResult:
        docs_by_slot = {d.slot_name: d for d in extracted_docs}
        tax_doc = docs_by_slot.get("tax_doc")
        bank_doc = docs_by_slot.get("bank_doc")
        dba_doc = docs_by_slot.get("dba_doc")

        tax_name = tax_doc.legal_name.value if tax_doc else None
        bank_holder = (bank_doc.bank_account_holder_name.value if bank_doc else None) or form.bank_account_holder_name

        # Determine name equivalence tier
        if entity_similarity(form.legal_name, bank_holder) >= 0.92 and (
            not tax_name or entity_similarity(form.legal_name, tax_name) >= 0.92
        ):
            if normalize_entity_name(form.legal_name) == normalize_entity_name(bank_holder):
                verdict = "EXACT_OR_SUFFIX_EQUIVALENT"
                expl = f"Form legal name '{form.legal_name}' and bank holder '{bank_holder}' match after corporate suffix normalization."
            else:
                verdict = "MINOR_LEXICAL_VARIANT"
                expl = f"Minor corporate wording match between '{form.legal_name}' and '{bank_holder}'."
        elif dba_doc and dba_doc.classified_type == "DBA_REGISTRATION":
            verdict = "VERIFIED_DBA_BRIDGE"
            expl = f"DBA certificate bridges legal entity '{form.legal_name}' and trade name '{form.trade_name}'."
        elif tax_name and bank_holder and entity_similarity(tax_name, bank_holder) >= 0.85 and form.trade_name:
            verdict = "UNVERIFIED_TRADE_NAME"
            expl = f"Submission uses trade name '{form.legal_name}' without DBA proof bridging to '{tax_name}'."
        elif bank_holder and "personal" in bank_holder.lower() and form.entity_type != "sole_proprietorship":
            verdict = "CORPORATE_VS_PERSONAL_MISMATCH"
            expl = f"Corporate entity '{form.legal_name}' cannot settle to personal account '{bank_holder}'."
        elif tax_name and entity_similarity(form.legal_name, tax_name) < 0.5:
            verdict = "UNRELATED_THIRD_PARTY_BENEFICIARY"
            expl = f"Tax certificate entity '{tax_name}' does not match submitted entity '{form.legal_name}'."
        elif bank_doc and bank_doc.classified_type == "INVOICE_WRONG_DOC" and form.trade_name:
            verdict = "UNVERIFIED_TRADE_NAME"
            expl = f"Submission uses trade name '{form.legal_name}' while W-9 states '{tax_name}' and no DBA proof was attached."
        else:
            verdict = "EXACT_OR_SUFFIX_EQUIVALENT"
            expl = "Entity names match across submitted documents."

        return AIReasoningResult(
            name_match_verdict=verdict,  # type: ignore[arg-type]
            name_match_confidence=0.95,
            name_match_explanation=expl,
            address_consistent=True,
            address_severity="PASS",
            address_explanation="Registered address is consistent across submitted documents.",
            forensic_findings=[],
            reasoning_summary=f"Evaluated '{form.legal_name}' ({form.jurisdiction}): {expl}",
        )

    async def draft_communications(
        self,
        case_id: str,
        version_number: int,
        resubmission_count: int,
        max_resubmissions: int,
        final_decision: str,
        vendor_code: str | None,
        form: VendorFormInput,
        all_findings: list[GateFinding],
        ai_reasoning: AIReasoningResult,
    ) -> CommsGenerationResult:
        if final_decision == "Approved":
            return CommsGenerationResult(
                vendor_email=OutboundEmailDraft(
                    subject=f"Welcome! Vendor Onboarding Approved — {vendor_code}",
                    to_email=form.contact_email,
                    body_markdown=f"Hello {form.contact_name},\n\nYour vendor profile for **{form.legal_name}** is approved (Vendor ID: `{vendor_code}`).",
                    action_items=[],
                ),
                internal_alert=None,
            )

        if final_decision == "Pending":
            pending_items = [f.summary for f in all_findings if f.severity == "PENDING_TRIGGER"]
            return CommsGenerationResult(
                vendor_email=OutboundEmailDraft(
                    subject=f"Action Required: Vendor Onboarding Pending ({case_id})",
                    to_email=form.contact_email,
                    body_markdown=f"Hello {form.contact_name},\n\nPlease resolve the following items and resubmit:\n" + "\n".join(f"- {x}" for x in pending_items),
                    action_items=pending_items,
                ),
                internal_alert=None,
            )

        reject_codes = [f.code for f in all_findings if f.severity == "REJECT_TRIGGER"]
        return CommsGenerationResult(
            vendor_email=OutboundEmailDraft(
                subject=f"Vendor Onboarding Status Update ({case_id})",
                to_email=form.contact_email,
                body_markdown=(
                    f"Hello {form.contact_name},\n\n"
                    "After compliance and verification review, we are unable to approve this vendor onboarding application under our vendor risk and compliance policy."
                ),
                action_items=[],
            ),
            internal_alert=InternalEscalationAlert(
                severity="CRITICAL",
                subject=f"[RISK ALERT] Rejected Vendor Onboarding {case_id} ({form.legal_name})",
                trigger_codes=reject_codes,
                forensic_summary="; ".join(f.summary for f in all_findings if f.severity == "REJECT_TRIGGER"),
                recommended_action="Block payout setup and escalate to Procurement Risk / Compliance.",
            ),
        )


@pytest.fixture()
def test_db_factory(tmp_path: Path):
    db_file = tmp_path / "test_onboarding.db"
    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
    Base.metadata.create_all(bind=engine)
    SessionTesting = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = SessionTesting()
    seed_reference_data(db)
    seed_default_admin(db)
    db.close()
    return SessionTesting


@pytest.fixture()
def admin_headers(test_db_factory) -> dict[str, str]:
    db = test_db_factory()
    try:
        admin = db.query(User).filter(User.role == "ops_admin").first()
        assert admin is not None
        token = create_access_token(admin)
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


@pytest.fixture()
def test_app(test_db_factory, tmp_path: Path):
    app = create_app()
    app.state.db_factory = test_db_factory
    app.state.ai_provider = FixtureAwareFakeAIProvider()
    app.state.storage = LocalFileStorage(base_dir=tmp_path / "uploads")
    app.state.background_tasks = set()
    return app
