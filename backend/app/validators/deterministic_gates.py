from datetime import UTC, date, datetime
from sqlalchemy.orm import Session

from app.config import settings
from app.models import SanctionsWatchlist, VendorMasterRegistry
from app.schemas import (
    AIReasoningResult,
    ExtractedDocumentData,
    GateFinding,
    NameMatchVerdict,
    VendorFormInput,
)
from app.validators.banking import normalize_alnum, validate_banking_details
from app.validators.freshness import evaluate_document_freshness
from app.validators.name_normalizer import entity_similarity, normalize_entity_name
from app.validators.tax_ids import (
    SUPPORTED_EU_COUNTRIES,
    detect_foreign_tax_id_jurisdiction,
    normalize_tax_id,
    validate_eu_vat,
    validate_in_gstin,
    validate_in_pan,
    validate_us_ein,
)


SUPPORTED_JURISDICTIONS = {"IN", "US", "EU"}

REQUIRED_FORM_FIELDS = [
    "legal_name",
    "entity_type",
    "jurisdiction",
    "registered_address",
    "contact_name",
    "contact_email",
    "tax_id",
    "bank_account_holder_name",
    "bank_name",
    "bank_routing_code",
    "bank_account_number",
]

EXPECTED_CLASSES_BY_SLOT: dict[str, set[str]] = {
    "tax_doc": {"GST_CERTIFICATE", "PAN_CARD", "IRS_W9", "EU_VAT_CERT"},
    "bank_doc": {"BANK_VERIFICATION_LETTER", "CANCELLED_CHEQUE"},
    "compliance_doc": {"INSURANCE_COI", "COMPLIANCE_CERT"},
    "dba_doc": {"DBA_REGISTRATION", "COMPLIANCE_CERT"},
}

EXPECTED_TAX_DOC_BY_JURISDICTION: dict[str, set[str]] = {
    "IN": {"GST_CERTIFICATE", "PAN_CARD"},
    "US": {"IRS_W9"},
    "EU": {"EU_VAT_CERT"},
}

TAMPERING_FLAGS = {
    "altered_font_or_overlay",
    "specimen_watermark_on_letter",
    "forged_signature",
    "redacted_account_digits",
    "tampered_metadata",
}

NAME_VERDICT_SEVERITY: dict[NameMatchVerdict, str] = {
    "EXACT_OR_SUFFIX_EQUIVALENT": "PASS",
    "MINOR_LEXICAL_VARIANT": "PASS",
    "VERIFIED_DBA_BRIDGE": "PASS",
    "UNVERIFIED_TRADE_NAME": "PENDING_TRIGGER",
    "CORPORATE_VS_PERSONAL_MISMATCH": "REJECT_TRIGGER",
    "UNRELATED_THIRD_PARTY_BENEFICIARY": "REJECT_TRIGGER",
}


def _levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ch_a in enumerate(a, start=1):
        curr = [i]
        for j, ch_b in enumerate(b, start=1):
            cost = 0 if ch_a == ch_b else 1
            curr.append(min(curr[-1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def run_deterministic_gates(
    form: VendorFormInput,
    extracted_docs: list[ExtractedDocumentData],
    db: Session,
    eval_date: date | None = None,
    unchanged_slots: list[str] | None = None,
) -> list[GateFinding]:
    """Execute deterministic policy Gates G1 through G6 against form, docs, and DB registries."""
    findings: list[GateFinding] = []
    today = eval_date or form.submission_date or datetime.now(UTC).date()
    decl_jur = (form.jurisdiction or "").strip().upper()
    docs_by_slot = {d.slot_name: d for d in extracted_docs}

    # Unchanged resubmission document check (if caller passed SHA-256 unchanged slots that failed previously)
    for slot in unchanged_slots or []:
        findings.append(
            GateFinding(
                gate_id="G1",
                gate_name="Completeness, Slot Match & Legibility",
                severity="PENDING_TRIGGER",
                code="UNCHANGED_RESUBMISSION_FILE",
                field=slot,
                summary=f"Document in '{slot}' has the exact same SHA-256 hash as the previously rejected version.",
            )
        )

    # --- Gate G1: Completeness, Slot Match & Legibility ---
    if decl_jur not in SUPPORTED_JURISDICTIONS:
        findings.append(
            GateFinding(
                gate_id="G1",
                gate_name="Completeness, Slot Match & Legibility",
                severity="REJECT_TRIGGER",
                code="UNSUPPORTED_JURISDICTION",
                field="jurisdiction",
                summary=f"Declared jurisdiction '{form.jurisdiction}' is outside v1 supported jurisdictions (IN, US, EU).",
            )
        )
    elif decl_jur == "EU":
        eu_cc = (form.eu_country_code or "").strip().upper()
        if not eu_cc:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="PENDING_TRIGGER",
                    code="MISSING_REQUIRED_FIELD_OR_DOC",
                    field="eu_country_code",
                    summary="EU vendor submission is missing 'eu_country_code' (DE, FR, NL, IE, ES, IT).",
                )
            )
        elif eu_cc not in SUPPORTED_EU_COUNTRIES:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="REJECT_TRIGGER",
                    code="UNSUPPORTED_JURISDICTION",
                    field="eu_country_code",
                    summary=f"EU country '{eu_cc}' is outside v1 supported EU member states {sorted(SUPPORTED_EU_COUNTRIES)}.",
                )
            )

    missing_fields = [f for f in REQUIRED_FORM_FIELDS if not str(getattr(form, f, "") or "").strip()]
    if missing_fields:
        findings.append(
            GateFinding(
                gate_id="G1",
                gate_name="Completeness, Slot Match & Legibility",
                severity="PENDING_TRIGGER",
                code="MISSING_REQUIRED_FIELD_OR_DOC",
                field=", ".join(missing_fields),
                summary=f"Required form fields missing: {', '.join(missing_fields)}.",
                details={"missing_fields": missing_fields},
            )
        )

    mandatory_slots = ["tax_doc", "bank_doc", "compliance_doc"]
    missing_slots = [s for s in mandatory_slots if s not in docs_by_slot]
    if missing_slots:
        findings.append(
            GateFinding(
                gate_id="G1",
                gate_name="Completeness, Slot Match & Legibility",
                severity="PENDING_TRIGGER",
                code="MISSING_REQUIRED_FIELD_OR_DOC",
                field=", ".join(missing_slots),
                summary=f"Missing mandatory documents for slots: {', '.join(missing_slots)}.",
                details={"missing_slots": missing_slots},
            )
        )

    for doc in extracted_docs:
        # Check tamper flags first
        tamper_hits = [flag for flag in doc.visual_anomaly_flags if flag in TAMPERING_FLAGS]
        if tamper_hits:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="REJECT_TRIGGER",
                    code="DOCUMENT_TAMPERING_SIGNAL",
                    field=doc.slot_name,
                    summary=f"Visual integrity anomaly detected in '{doc.slot_name}': {', '.join(tamper_hits)}.",
                    details={"flags": tamper_hits},
                )
            )

        expected_classes = EXPECTED_CLASSES_BY_SLOT.get(doc.slot_name, set())
        if "password_protected_pdf" in doc.visual_anomaly_flags:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="PENDING_TRIGGER",
                    code="PASSWORD_PROTECTED_PDF",
                    field=doc.slot_name,
                    summary=f"Uploaded PDF in '{doc.slot_name}' is password-protected; please upload an unlocked PDF copy.",
                )
            )
        elif doc.classified_type == "UNREADABLE" or doc.legibility_score < settings.min_legibility_score:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="PENDING_TRIGGER",
                    code="LOW_EXTRACTION_CONFIDENCE",
                    field=doc.slot_name,
                    summary=f"Document in '{doc.slot_name}' has low legibility ({doc.legibility_score:.2f} < {settings.min_legibility_score}).",
                    details={"legibility_score": doc.legibility_score, "classified_type": doc.classified_type},
                )
            )
        elif expected_classes and doc.classified_type not in expected_classes:
            findings.append(
                GateFinding(
                    gate_id="G1",
                    gate_name="Completeness, Slot Match & Legibility",
                    severity="PENDING_TRIGGER",
                    code="WRONG_DOCUMENT_ATTACHED",
                    field=doc.slot_name,
                    summary=f"Wrong document attached in '{doc.slot_name}': classified as '{doc.classified_type}', expected one of {sorted(expected_classes)}.",
                    details={"classified_type": doc.classified_type, "expected": sorted(expected_classes)},
                )
            )
        else:
            # Check critical extracted field confidence
            low_conf_fields: list[str] = []
            if doc.slot_name == "tax_doc":
                for fname in ("tax_id", "legal_name"):
                    fval = getattr(doc, fname)
                    if fval.value and fval.confidence < settings.min_critical_field_confidence:
                        low_conf_fields.append(f"{fname} ({fval.confidence:.2f})")
            elif doc.slot_name == "bank_doc":
                for fname in ("bank_account_holder_name", "bank_routing_code", "bank_account_number", "iban"):
                    fval = getattr(doc, fname)
                    if fval.value and fval.confidence < settings.min_critical_field_confidence:
                        low_conf_fields.append(f"{fname} ({fval.confidence:.2f})")
            elif doc.slot_name == "compliance_doc":
                if doc.expiry_date.value and doc.expiry_date.confidence < settings.min_critical_field_confidence:
                    low_conf_fields.append(f"expiry_date ({doc.expiry_date.confidence:.2f})")

            if low_conf_fields:
                findings.append(
                    GateFinding(
                        gate_id="G1",
                        gate_name="Completeness, Slot Match & Legibility",
                        severity="PENDING_TRIGGER",
                        code="LOW_EXTRACTION_CONFIDENCE",
                        field=doc.slot_name,
                        summary=f"Low extraction confidence in '{doc.slot_name}' for: {', '.join(low_conf_fields)}.",
                        details={"low_conf_fields": low_conf_fields},
                    )
                )

    if not any(f.gate_id == "G1" and f.severity in {"PENDING_TRIGGER", "REJECT_TRIGGER"} for f in findings):
        findings.append(
            GateFinding(
                gate_id="G1",
                gate_name="Completeness, Slot Match & Legibility",
                severity="PASS",
                code="COMPLETENESS_VERIFIED",
                summary="All mandatory fields, documents, slot alignments, and legibility thresholds passed.",
            )
        )

    # --- Gate G2: Jurisdiction & Tax ID Integrity ---
    tax_doc = docs_by_slot.get("tax_doc")
    form_tax_norm = normalize_tax_id(form.tax_id)
    doc_tax_norm = normalize_tax_id(tax_doc.tax_id.value) if tax_doc else ""

    if decl_jur in SUPPORTED_JURISDICTIONS:
        foreign_form_tax = detect_foreign_tax_id_jurisdiction(form.tax_id, decl_jur)
        foreign_doc_tax = detect_foreign_tax_id_jurisdiction(doc_tax_norm, decl_jur) if doc_tax_norm else None

        if foreign_form_tax or foreign_doc_tax:
            findings.append(
                GateFinding(
                    gate_id="G2",
                    gate_name="Jurisdiction & Tax ID Integrity",
                    severity="REJECT_TRIGGER",
                    code="JURISDICTION_CONFLICT",
                    field="tax_id",
                    summary=f"Tax ID matches '{foreign_form_tax or foreign_doc_tax}', conflicting with declared jurisdiction '{decl_jur}'.",
                )
            )
        elif tax_doc and tax_doc.classified_type in {"GST_CERTIFICATE", "PAN_CARD", "IRS_W9", "EU_VAT_CERT"}:
            if tax_doc.classified_type not in EXPECTED_TAX_DOC_BY_JURISDICTION.get(decl_jur, set()):
                findings.append(
                    GateFinding(
                        gate_id="G2",
                        gate_name="Jurisdiction & Tax ID Integrity",
                        severity="REJECT_TRIGGER",
                        code="JURISDICTION_CONFLICT",
                        field="tax_doc",
                        summary=f"Uploaded tax document '{tax_doc.classified_type}' does not belong to declared jurisdiction '{decl_jur}'.",
                    )
                )

        # Run jurisdiction-specific tax checks on form tax_id
        if form_tax_norm:
            if decl_jur == "IN":
                if len(form_tax_norm) == 10 and form_tax_norm.isalnum():
                    if not (form.gst_exempt and form.entity_type == "sole_proprietorship"):
                        findings.append(
                            GateFinding(
                                gate_id="G2",
                                gate_name="Jurisdiction & Tax ID Integrity",
                                severity="PENDING_TRIGGER",
                                code="MISSING_REQUIRED_FIELD_OR_DOC",
                                field="tax_id",
                                summary="15-character GSTIN is required for non-exempt Indian entities; check 'GST Exempt Sole Proprietor' if registering with PAN only.",
                            )
                        )
                    tax_res = validate_in_pan(form_tax_norm, entity_type=form.entity_type)
                else:
                    tax_res = validate_in_gstin(form_tax_norm, entity_type=form.entity_type)
                if not tax_res.valid:
                    sev = "REJECT_TRIGGER" if tax_res.code == "PERSONAL_PAN_FOR_CORPORATE_ENTITY" else "PENDING_TRIGGER"
                    code = "CROSS_DOC_IDENTITY_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR"
                    findings.append(
                        GateFinding(
                            gate_id="G2",
                            gate_name="Jurisdiction & Tax ID Integrity",
                            severity=sev,
                            code=code,
                            field="tax_id",
                            summary=tax_res.message,
                            details={"tax_code": tax_res.code},
                        )
                    )
                else:
                    # Also validate secondary PAN & check embedded PAN consistency
                    if form.secondary_tax_id:
                        sec_pan_res = validate_in_pan(form.secondary_tax_id, entity_type=form.entity_type)
                        if not sec_pan_res.valid:
                            sev = "REJECT_TRIGGER" if sec_pan_res.code == "PERSONAL_PAN_FOR_CORPORATE_ENTITY" else "PENDING_TRIGGER"
                            findings.append(
                                GateFinding(
                                    gate_id="G2",
                                    gate_name="Jurisdiction & Tax ID Integrity",
                                    severity=sev,
                                    code="CROSS_DOC_IDENTITY_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR",
                                    field="secondary_tax_id",
                                    summary=sec_pan_res.message,
                                )
                            )
                        elif len(form_tax_norm) == 15 and form_tax_norm[2:12] != sec_pan_res.normalized:
                            findings.append(
                                GateFinding(
                                    gate_id="G2",
                                    gate_name="Jurisdiction & Tax ID Integrity",
                                    severity="REJECT_TRIGGER",
                                    code="CROSS_DOC_IDENTITY_CONFLICT",
                                    field="secondary_tax_id",
                                    summary=f"GSTIN embedded PAN '{form_tax_norm[2:12]}' conflicts with declared PAN '{sec_pan_res.normalized}'.",
                                )
                            )

                # Validate extracted doc GSTIN PAN entity code as well
                if doc_tax_norm and len(doc_tax_norm) == 15:
                    doc_gstin_res = validate_in_gstin(doc_tax_norm, entity_type=form.entity_type)
                    if not doc_gstin_res.valid:
                        sev = "REJECT_TRIGGER" if doc_gstin_res.code == "PERSONAL_PAN_FOR_CORPORATE_ENTITY" else "PENDING_TRIGGER"
                        findings.append(
                            GateFinding(
                                gate_id="G2",
                                gate_name="Jurisdiction & Tax ID Integrity",
                                severity=sev,
                                code="CROSS_DOC_IDENTITY_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR",
                                field="tax_doc.tax_id",
                                summary=f"Extracted certificate GSTIN check failed: {doc_gstin_res.message}",
                            )
                        )

            elif decl_jur == "US":
                ein_res = validate_us_ein(form.tax_id, entity_type=form.entity_type)
                if not ein_res.valid:
                    sev = "REJECT_TRIGGER" if ein_res.code == "SSN_FORMAT_FOR_CORPORATE_ENTITY" else "PENDING_TRIGGER"
                    findings.append(
                        GateFinding(
                            gate_id="G2",
                            gate_name="Jurisdiction & Tax ID Integrity",
                            severity=sev,
                            code="CROSS_DOC_IDENTITY_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR",
                            field="tax_id",
                            summary=ein_res.message,
                        )
                    )

            elif decl_jur == "EU":
                vat_res = validate_eu_vat(form.tax_id, expected_country=form.eu_country_code)
                if not vat_res.valid:
                    sev = "REJECT_TRIGGER" if vat_res.conflict_jurisdiction else "PENDING_TRIGGER"
                    findings.append(
                        GateFinding(
                            gate_id="G2",
                            gate_name="Jurisdiction & Tax ID Integrity",
                            severity=sev,
                            code="JURISDICTION_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR",
                            field="tax_id",
                            summary=vat_res.message,
                        )
                    )

        if form_tax_norm and not any(f.gate_id == "G2" for f in findings):
            findings.append(
                GateFinding(
                    gate_id="G2",
                    gate_name="Jurisdiction & Tax ID Integrity",
                    severity="PASS",
                    code="TAX_ID_VERIFIED",
                    field="tax_id",
                    summary=f"Tax identifier '{form_tax_norm}' passed {decl_jur} format and checksum validation.",
                )
            )

    # --- Gate G3: Banking Routing & Account Validation ---
    bank_doc = docs_by_slot.get("bank_doc")
    if decl_jur in SUPPORTED_JURISDICTIONS:
        bank_res = validate_banking_details(
            jurisdiction=decl_jur,
            raw_routing=form.bank_routing_code,
            raw_account_or_iban=form.bank_account_number,
            eu_country_code=form.eu_country_code,
        )
        if not bank_res.valid:
            sev = "REJECT_TRIGGER" if bank_res.conflict_jurisdiction else "PENDING_TRIGGER"
            code = "JURISDICTION_CONFLICT" if sev == "REJECT_TRIGGER" else "TAX_OR_BANK_CHECKSUM_ERROR"
            findings.append(
                GateFinding(
                    gate_id="G3",
                    gate_name="Banking Routing & Account Validation",
                    severity=sev,
                    code=code,
                    field="bank_routing_code",
                    summary=bank_res.message,
                    details={"bank_code": bank_res.code},
                )
            )
        # Also inspect extracted bank_doc for foreign rails even if form appeared local!
        if bank_doc:
            doc_routing = normalize_alnum(bank_doc.bank_routing_code.value)
            doc_acct = normalize_alnum(bank_doc.iban.value or bank_doc.bank_account_number.value)
            if doc_routing or doc_acct:
                doc_bank_res = validate_banking_details(
                    jurisdiction=decl_jur,
                    raw_routing=doc_routing or form.bank_routing_code,
                    raw_account_or_iban=doc_acct or form.bank_account_number,
                    eu_country_code=form.eu_country_code,
                )
                if not doc_bank_res.valid and doc_bank_res.conflict_jurisdiction:
                    findings.append(
                        GateFinding(
                            gate_id="G3",
                            gate_name="Banking Routing & Account Validation",
                            severity="REJECT_TRIGGER",
                            code="JURISDICTION_CONFLICT",
                            field="bank_doc",
                            summary=f"Extracted bank document conflicts with declared jurisdiction: {doc_bank_res.message}",
                        )
                    )

        if not any(f.gate_id == "G3" for f in findings):
            findings.append(
                GateFinding(
                    gate_id="G3",
                    gate_name="Banking Routing & Account Validation",
                    severity="PASS",
                    code="BANKING_VERIFIED",
                    field="bank_routing_code",
                    summary=bank_res.message,
                )
            )

    # --- Gate G4: Document Freshness & Status ---
    g4_findings = evaluate_document_freshness(extracted_docs, eval_date=today)
    findings.extend(g4_findings)

    # --- Gate G5: Watchlist & Duplicate Registry ---
    form_acct_norm = normalize_alnum(form.bank_account_number)
    form_routing_norm = normalize_alnum(form.bank_routing_code)
    doc_acct_norm = normalize_alnum((bank_doc.iban.value or bank_doc.bank_account_number.value) if bank_doc else "")
    doc_routing_norm = normalize_alnum(bank_doc.bank_routing_code.value if bank_doc else "")

    candidate_names = [
        form.legal_name,
        form.trade_name,
        form.bank_account_holder_name,
        tax_doc.legal_name.value if tax_doc else None,
        bank_doc.bank_account_holder_name.value if bank_doc else None,
    ]
    candidate_tax_ids = {t for t in (form_tax_norm, doc_tax_norm) if t}
    candidate_accounts = {a for a in (form_acct_norm, doc_acct_norm) if a}

    watchlist_entries = db.query(SanctionsWatchlist).filter(SanctionsWatchlist.active.is_(True)).all()
    sanctions_hit = False
    for entry in watchlist_entries:
        if entry.tax_id and normalize_tax_id(entry.tax_id) in candidate_tax_ids:
            sanctions_hit = True
            findings.append(
                GateFinding(
                    gate_id="G5",
                    gate_name="Watchlist & Duplicate Registry",
                    severity="REJECT_TRIGGER",
                    code="SANCTIONS_WATCHLIST_HIT",
                    field="tax_id",
                    summary=f"Tax ID matches active watchlist entry {entry.entry_id} ({entry.source_list}).",
                    details={"entry_id": entry.entry_id, "source_list": entry.source_list, "reason": entry.reason},
                )
            )
            break
        if entry.bank_account_number and normalize_alnum(entry.bank_account_number) in candidate_accounts:
            sanctions_hit = True
            findings.append(
                GateFinding(
                    gate_id="G5",
                    gate_name="Watchlist & Duplicate Registry",
                    severity="REJECT_TRIGGER",
                    code="SANCTIONS_WATCHLIST_HIT",
                    field="bank_account_number",
                    summary=f"Bank account matches active watchlist entry {entry.entry_id} ({entry.source_list}).",
                    details={"entry_id": entry.entry_id, "source_list": entry.source_list},
                )
            )
            break
        watch_names = [entry.entity_name] + list(entry.aliases_json or [])
        for cand in candidate_names:
            if not cand:
                continue
            best_sim = max(entity_similarity(cand, wn) for wn in watch_names)
            if best_sim >= settings.sanctions_fuzzy_threshold:
                sanctions_hit = True
                findings.append(
                    GateFinding(
                        gate_id="G5",
                        gate_name="Watchlist & Duplicate Registry",
                        severity="REJECT_TRIGGER",
                        code="SANCTIONS_WATCHLIST_HIT",
                        field="legal_name",
                        summary=f"Entity name '{cand}' matched watchlist entry '{entry.entity_name}' ({entry.source_list}, score={best_sim:.2f}).",
                        details={"entry_id": entry.entry_id, "source_list": entry.source_list, "score": round(best_sim, 3)},
                    )
                )
                break
        if sanctions_hit:
            break

    # Duplicate Bank Account & Duplicate Active Vendor check against VendorMasterRegistry
    active_vendors = db.query(VendorMasterRegistry).filter(VendorMasterRegistry.status == "Active").all()
    dup_bank_hit = False
    dup_tax_hit = False
    for v in active_vendors:
        v_tax = normalize_tax_id(v.tax_id)
        v_acct = normalize_alnum(v.iban or v.bank_account_number)
        v_rout = normalize_alnum(v.bank_routing_code)

        # Check duplicate bank account across different tax IDs / legal entities
        bank_matches_form = bool(form_acct_norm and v_acct == form_acct_norm and (not v_rout or not form_routing_norm or v_rout == form_routing_norm))
        bank_matches_doc = bool(doc_acct_norm and v_acct == doc_acct_norm and (not v_rout or not doc_routing_norm or v_rout == doc_routing_norm))
        if (bank_matches_form or bank_matches_doc) and form_tax_norm and v_tax != form_tax_norm:
            dup_bank_hit = True
            findings.append(
                GateFinding(
                    gate_id="G5",
                    gate_name="Watchlist & Duplicate Registry",
                    severity="REJECT_TRIGGER",
                    code="DUPLICATE_BANK_ACCOUNT",
                    field="bank_account_number",
                    summary=(
                        f"Bank account is already registered to active vendor '{v.legal_name}' "
                        f"({v.vendor_code}, Tax ID {v.tax_id}). Potential payment diversion."
                    ),
                    details={"existing_vendor_code": v.vendor_code, "existing_vendor_name": v.legal_name},
                )
            )
            break

        # Check duplicate tax ID
        if form_tax_norm and v_tax == form_tax_norm:
            dup_tax_hit = True
            if entity_similarity(form.legal_name, v.legal_name) >= 0.85:
                findings.append(
                    GateFinding(
                        gate_id="G5",
                        gate_name="Watchlist & Duplicate Registry",
                        severity="PENDING_TRIGGER",
                        code="DUPLICATE_ACTIVE_VENDOR",
                        field="tax_id",
                        summary=f"Tax ID '{form_tax_norm}' is already active under '{v.legal_name}' ({v.vendor_code}). Confirm whether this is a profile update.",
                        details={"existing_vendor_code": v.vendor_code},
                    )
                )
            else:
                findings.append(
                    GateFinding(
                        gate_id="G5",
                        gate_name="Watchlist & Duplicate Registry",
                        severity="REJECT_TRIGGER",
                        code="CROSS_DOC_IDENTITY_CONFLICT",
                        field="tax_id",
                        summary=f"Tax ID '{form_tax_norm}' is registered to a different legal entity '{v.legal_name}' ({v.vendor_code}).",
                        details={"existing_vendor_code": v.vendor_code},
                    )
                )

    if not sanctions_hit and not dup_bank_hit and not dup_tax_hit:
        findings.append(
            GateFinding(
                gate_id="G5",
                gate_name="Watchlist & Duplicate Registry",
                severity="PASS",
                code="REGISTRY_AND_WATCHLIST_CLEAR",
                summary="No sanctions watchlist hits or duplicate bank/tax conflicts found.",
            )
        )

    # --- Gate G6: Exact Cross-Field Consistency ---
    g6_issues = False
    if tax_doc and form_tax_norm and doc_tax_norm and form_tax_norm != doc_tax_norm:
        g6_issues = True
        dist = _levenshtein(form_tax_norm, doc_tax_norm)
        if dist <= 2:
            findings.append(
                GateFinding(
                    gate_id="G6",
                    gate_name="Exact Cross-Field Consistency",
                    severity="PENDING_TRIGGER",
                    code="FORM_DOC_TRANSCRIPTION_MISMATCH",
                    field="tax_id",
                    summary=f"Form Tax ID '{form_tax_norm}' differs slightly (edit distance={dist}) from tax document '{doc_tax_norm}'.",
                    details={"form_value": form_tax_norm, "doc_value": doc_tax_norm, "edit_distance": dist},
                )
            )
        else:
            findings.append(
                GateFinding(
                    gate_id="G6",
                    gate_name="Exact Cross-Field Consistency",
                    severity="REJECT_TRIGGER",
                    code="CROSS_DOC_IDENTITY_CONFLICT",
                    field="tax_id",
                    summary=f"Form Tax ID '{form_tax_norm}' conflicts materially with extracted tax document ID '{doc_tax_norm}'.",
                    details={"form_value": form_tax_norm, "doc_value": doc_tax_norm, "edit_distance": dist},
                )
            )

    if bank_doc:
        if form_routing_norm and doc_routing_norm and form_routing_norm != doc_routing_norm:
            g6_issues = True
            dist = _levenshtein(form_routing_norm, doc_routing_norm)
            sev = "PENDING_TRIGGER" if dist <= 2 else "REJECT_TRIGGER"
            code = "FORM_DOC_TRANSCRIPTION_MISMATCH" if dist <= 2 else "CROSS_DOC_IDENTITY_CONFLICT"
            findings.append(
                GateFinding(
                    gate_id="G6",
                    gate_name="Exact Cross-Field Consistency",
                    severity=sev,
                    code=code,
                    field="bank_routing_code",
                    summary=f"Form routing '{form_routing_norm}' differs from bank document routing '{doc_routing_norm}'.",
                    details={"form_value": form_routing_norm, "doc_value": doc_routing_norm, "edit_distance": dist},
                )
            )

        if form_acct_norm and doc_acct_norm and form_acct_norm != doc_acct_norm:
            g6_issues = True
            dist = _levenshtein(form_acct_norm, doc_acct_norm)
            sev = "PENDING_TRIGGER" if dist <= 2 else "REJECT_TRIGGER"
            code = "FORM_DOC_TRANSCRIPTION_MISMATCH" if dist <= 2 else "CROSS_DOC_IDENTITY_CONFLICT"
            findings.append(
                GateFinding(
                    gate_id="G6",
                    gate_name="Exact Cross-Field Consistency",
                    severity=sev,
                    code=code,
                    field="bank_account_number",
                    summary=f"Form bank account '{form_acct_norm}' differs from bank document account '{doc_acct_norm}'.",
                    details={"form_value": form_acct_norm, "doc_value": doc_acct_norm, "edit_distance": dist},
                )
            )

    comp_doc = docs_by_slot.get("compliance_doc")
    comp_tax_norm = normalize_tax_id(comp_doc.tax_id.value) if comp_doc else ""
    if doc_tax_norm and comp_tax_norm and doc_tax_norm != comp_tax_norm:
        g6_issues = True
        findings.append(
            GateFinding(
                gate_id="G6",
                gate_name="Exact Cross-Field Consistency",
                severity="REJECT_TRIGGER",
                code="CROSS_DOC_IDENTITY_CONFLICT",
                field="compliance_doc.tax_id",
                summary=f"Compliance certificate Tax ID '{comp_tax_norm}' conflicts with tax document ID '{doc_tax_norm}'.",
            )
        )

    if not g6_issues:
        findings.append(
            GateFinding(
                gate_id="G6",
                gate_name="Exact Cross-Field Consistency",
                severity="PASS",
                code="CROSS_FIELD_EXACT_MATCH",
                summary="Tax ID, routing code, and bank account match exactly between form and extracted documents.",
            )
        )

    return findings


def decide_final_outcome(
    deterministic_findings: list[GateFinding],
    ai_reasoning: AIReasoningResult,
    resubmission_count: int,
) -> tuple[str, list[GateFinding]]:
    """
    Stage 5: Deterministic Decision Precedence Engine (REJECTED > PENDING > APPROVED).
    Returns (final_decision, combined_findings).
    """
    combined = list(deterministic_findings)

    # Convert AI name match verdict into a formal finding
    name_sev = NAME_VERDICT_SEVERITY[ai_reasoning.name_match_verdict]
    name_code = {
        "EXACT_OR_SUFFIX_EQUIVALENT": "NAME_EQUIVALENT",
        "MINOR_LEXICAL_VARIANT": "NAME_EQUIVALENT_MINOR_VARIANT",
        "VERIFIED_DBA_BRIDGE": "NAME_EQUIVALENT_DBA",
        "UNVERIFIED_TRADE_NAME": "UNVERIFIED_TRADE_NAME",
        "CORPORATE_VS_PERSONAL_MISMATCH": "NAME_MISMATCH_CORPORATE_PERSONAL",
        "UNRELATED_THIRD_PARTY_BENEFICIARY": "NAME_MISMATCH_THIRD_PARTY",
    }[ai_reasoning.name_match_verdict]

    combined.append(
        GateFinding(
            gate_id="AI-NAME",
            gate_name="Legal Entity Name & Beneficiary Equivalence",
            severity=name_sev,  # type: ignore[arg-type]
            code=name_code,
            field="bank_account_holder_name",
            summary=ai_reasoning.name_match_explanation,
            details={
                "verdict": ai_reasoning.name_match_verdict,
                "confidence": ai_reasoning.name_match_confidence,
            },
        )
    )

    # Convert AI address & forensic findings
    combined.append(
        GateFinding(
            gate_id="AI-ADDR",
            gate_name="Cross-Document Address Coherence",
            severity=ai_reasoning.address_severity,
            code="ADDRESS_COHERENT" if ai_reasoning.address_severity in {"PASS", "WARN"} else "ADDRESS_CONFLICT",
            field="registered_address",
            summary=ai_reasoning.address_explanation,
        )
    )

    DATE_HALLUCINATION_MARKERS = ("FUTURE", "DATE", "EXPIR", "STALE")
    for idx, ff in enumerate(ai_reasoning.forensic_findings, start=1):
        upper_code = (ff.code or "").upper()
        upper_cat = (ff.category or "").upper()
        # Deterministic Gate G4 owns all temporal/date arithmetic; never let LLM date math override G4.
        if any(m in upper_code or m in upper_cat for m in DATE_HALLUCINATION_MARKERS):
            continue
        combined.append(
            GateFinding(
                gate_id=f"AI-FORENSIC-{idx}",
                gate_name=f"Forensic Check ({ff.category})",
                severity=ff.severity,
                code=ff.code,
                summary=ff.summary,
                details={"evidence": ff.evidence},
            )
        )

    has_reject = any(f.severity == "REJECT_TRIGGER" for f in combined)
    has_pending = any(f.severity == "PENDING_TRIGGER" for f in combined)

    if has_reject:
        return "Rejected", combined

    if has_pending:
        if resubmission_count >= settings.max_resubmissions:
            combined.append(
                GateFinding(
                    gate_id="POLICY-CAP",
                    gate_name="Resubmission Attempt Policy",
                    severity="REJECT_TRIGGER",
                    code="MAX_RESUBMISSIONS_EXCEEDED",
                    summary=f"Maximum of {settings.max_resubmissions} resubmission attempts exhausted with unresolved pending items.",
                    details={"resubmission_count": resubmission_count, "max": settings.max_resubmissions},
                )
            )
            return "Rejected", combined
        return "Pending", combined

    return "Approved", combined
