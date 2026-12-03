from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field


Jurisdiction = Literal["IN", "US", "EU"]
EntityType = Literal["corporation", "llc", "private_limited", "partnership", "sole_proprietorship"]
CaseStatus = Literal["Submitted", "Validating", "Approved", "Pending", "Rejected", "Resubmitted"]
FindingSeverity = Literal["PASS", "WARN", "PENDING_TRIGGER", "REJECT_TRIGGER"]
DocumentSlot = Literal["tax_doc", "bank_doc", "compliance_doc", "dba_doc"]
UserRole = Literal["ops_admin", "compliance_reviewer"]
ReviewAction = Literal["manual_approve", "request_clarification", "confirm_reject", "add_note"]

DocumentClass = Literal[
    "GST_CERTIFICATE",
    "PAN_CARD",
    "IRS_W9",
    "EU_VAT_CERT",
    "BANK_VERIFICATION_LETTER",
    "CANCELLED_CHEQUE",
    "INSURANCE_COI",
    "COMPLIANCE_CERT",
    "DBA_REGISTRATION",
    "INVOICE_WRONG_DOC",
    "UNRELATED_OR_BLANK",
    "UNREADABLE",
]

NameMatchVerdict = Literal[
    "EXACT_OR_SUFFIX_EQUIVALENT",
    "MINOR_LEXICAL_VARIANT",
    "VERIFIED_DBA_BRIDGE",
    "UNVERIFIED_TRADE_NAME",
    "CORPORATE_VS_PERSONAL_MISMATCH",
    "UNRELATED_THIRD_PARTY_BENEFICIARY",
]


# --- Auth Schemas ---
class SignupRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=255)
    organization_name: str = Field(default="Procurement Operations", max_length=255)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    organization_name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class AuthResponse(BaseModel):
    user: UserOut
    access_token: str


# --- Core Vendor Form & AI Extraction Schemas ---
class VendorFormInput(BaseModel):
    legal_name: str = Field(..., min_length=1)
    trade_name: str | None = None
    entity_type: str = Field(..., description="corporation, llc, private_limited, partnership, sole_proprietorship")
    jurisdiction: str = Field(..., description="IN, US, EU (or other to test unsupported jurisdiction)")
    eu_country_code: str | None = Field(default=None, description="DE, FR, NL, IE, ES, IT when jurisdiction=EU")
    registered_address: str = Field(..., min_length=1)
    contact_name: str = Field(..., min_length=1)
    contact_email: str = Field(..., min_length=3)
    tax_id: str = Field(default="")
    secondary_tax_id: str | None = None
    bank_account_holder_name: str = Field(default="")
    bank_name: str = Field(default="")
    bank_routing_code: str = Field(default="", description="IFSC / ABA / BIC")
    bank_account_number: str = Field(default="", description="Account number or IBAN")
    submission_date: date | None = None
    gst_exempt: bool = False
    website_hp: str | None = Field(default=None, description="Honeypot field for spam bots")


class ExtractedFieldValue(BaseModel):
    value: str | None = None
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence_quote: str | None = None


class ExtractedDocumentData(BaseModel):
    """Strict schema returned by Stage 2 Gemini multimodal extraction."""

    slot_name: str
    classified_type: DocumentClass
    legibility_score: float = Field(ge=0.0, le=1.0)
    visual_anomaly_flags: list[str] = Field(default_factory=list)
    legal_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    trade_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    entity_type_hint: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    tax_id: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    secondary_tax_id: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    registration_status: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    address: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    bank_account_holder_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    bank_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    bank_routing_code: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    bank_account_number: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    iban: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    issue_date: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    expiry_date: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    signature_present: bool | None = None
    signatory_name: ExtractedFieldValue = Field(default_factory=ExtractedFieldValue)
    extraction_notes: str = ""


class BatchDocumentExtractionResult(BaseModel):
    """Batch Stage 2 extraction wrapper reducing multi-document API call count."""

    documents: list[ExtractedDocumentData]


class GateFinding(BaseModel):
    gate_id: str
    gate_name: str
    severity: FindingSeverity
    code: str
    field: str | None = None
    summary: str
    details: dict = Field(default_factory=dict)


class ForensicFinding(BaseModel):
    category: str
    severity: FindingSeverity
    code: str
    summary: str
    evidence: str


class AIReasoningResult(BaseModel):
    """Strict schema returned by Stage 4 Gemini semantic & forensic reasoning."""

    name_match_verdict: NameMatchVerdict
    name_match_confidence: float = Field(ge=0.0, le=1.0)
    name_match_explanation: str
    address_consistent: bool
    address_severity: FindingSeverity = "PASS"
    address_explanation: str
    forensic_findings: list[ForensicFinding] = Field(default_factory=list)
    reasoning_summary: str


class OutboundEmailDraft(BaseModel):
    subject: str
    to_email: str
    cc_internal: list[str] = Field(default_factory=list)
    body_markdown: str
    action_items: list[str] = Field(default_factory=list)


class InternalEscalationAlert(BaseModel):
    severity: Literal["HIGH", "CRITICAL"]
    subject: str
    trigger_codes: list[str]
    forensic_summary: str
    recommended_action: str


class CommsGenerationResult(BaseModel):
    vendor_email: OutboundEmailDraft
    internal_alert: InternalEscalationAlert | None = None


class CaseCreatedResponse(BaseModel):
    case_id: str
    run_id: str
    version_number: int
    status: str
    stream_url: str
    stream_token: str | None = None


class DocumentSummary(BaseModel):
    doc_id: str
    slot_name: str
    filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    storage_provider: str = "local"
    classified_type: str | None = None
    legibility_score: float | None = None
    extracted_json: dict | None = None
    visual_anomaly_flags_json: list | None = None


class AuditEventOut(BaseModel):
    event_id: int
    case_id: str
    run_id: str
    event_type: str
    stage: str
    from_state: str | None = None
    to_state: str | None = None
    actor: str
    message: str
    details_json: dict
    timestamp: datetime


class EmailDeliveryOut(BaseModel):
    id: str
    case_id: str
    run_id: str | None = None
    recipient: str
    intended_recipient: str
    email_type: str
    subject: str
    provider: str
    provider_message_id: str | None = None
    status: str
    error_message: str | None = None
    sent_at: datetime


class ValidationRunOut(BaseModel):
    run_id: str
    version_id: str
    status: str
    final_decision: str | None = None
    deterministic_findings_json: list
    ai_reasoning_json: dict | None = None
    ai_summary: str | None = None
    outbound_vendor_email_json: dict | None = None
    internal_alert_json: dict | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class CaseSummaryOut(BaseModel):
    case_id: str
    status: str
    current_version: int
    resubmission_count: int
    declared_jurisdiction: str
    eu_country_code: str | None = None
    legal_name: str
    trade_name: str | None = None
    entity_type: str
    contact_email: str
    vendor_code: str | None = None
    submission_channel: str = "ops_console"
    review_source: str = "auto"
    reviewed_by_email: str | None = None
    reviewed_at: datetime | None = None
    latest_run_id: str | None = None
    latest_decision: str | None = None
    latest_run_duration_ms: int | None = None
    created_at: datetime
    updated_at: datetime


class VersionDetailOut(BaseModel):
    version_id: str
    version_number: int
    form_payload_json: dict
    diff_from_previous_json: dict | None = None
    submitted_at: datetime
    documents: list[DocumentSummary]


class CaseDetailOut(CaseSummaryOut):
    pii_masked: bool = True
    versions: list[VersionDetailOut]
    runs: list[ValidationRunOut]
    audit_events: list[AuditEventOut]
    email_deliveries: list[EmailDeliveryOut] = Field(default_factory=list)


class RevealedPIIOut(BaseModel):
    case_id: str
    tax_id: str | None = None
    secondary_tax_id: str | None = None
    bank_routing_code: str | None = None
    bank_account_number: str | None = None
    iban: str | None = None
    documents_extracted: dict[str, dict] = Field(default_factory=dict)


# --- HITL Review, Webhooks & Portal Schemas ---
class ReviewActionRequest(BaseModel):
    action: ReviewAction
    rationale: str = Field(..., min_length=1, max_length=2000)


class WebhookCreateRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=512)
    description: str = Field(default="", max_length=255)
    events: list[str] = Field(
        default_factory=lambda: ["case.approved", "case.pending", "case.rejected", "case.resubmitted"]
    )
    signing_secret: str | None = Field(default=None, max_length=255)


class WebhookEndpointOut(BaseModel):
    id: str
    url: str
    description: str
    events: list[str]
    is_active: bool
    created_by: str
    created_at: datetime


class WebhookDeliveryOut(BaseModel):
    id: str
    endpoint_id: str
    case_id: str | None = None
    event_type: str
    http_status: int | None = None
    success: bool
    error_message: str | None = None
    attempt_count: int
    delivered_at: datetime


class PortalResubmitInfoOut(BaseModel):
    case_id: str
    legal_name: str
    trade_name: str | None = None
    entity_type: str
    declared_jurisdiction: str
    eu_country_code: str | None = None
    resubmission_count: int
    max_resubmissions: int
    attempts_remaining: int
    expires_at: datetime
    safe_form_payload: dict
    pending_action_items: list[dict]
    uploaded_slots: list[dict]
