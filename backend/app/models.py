from datetime import UTC, datetime
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(255))
    organization_name: Mapped[str] = mapped_column(String(255), default="Internal Ops")
    password_hash: Mapped[str] = mapped_column(String(512))
    role: Mapped[str] = mapped_column(String(32), default="compliance_reviewer")  # ops_admin | compliance_reviewer
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OnboardingCase(Base):
    __tablename__ = "onboarding_cases"

    case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), index=True, default="Submitted")
    current_version: Mapped[int] = mapped_column(Integer, default=1)
    resubmission_count: Mapped[int] = mapped_column(Integer, default=0)
    declared_jurisdiction: Mapped[str] = mapped_column(String(16), index=True)
    eu_country_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    legal_name: Mapped[str] = mapped_column(String(255), index=True)
    trade_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entity_type: Mapped[str] = mapped_column(String(64))
    contact_email: Mapped[str] = mapped_column(String(255))
    vendor_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    submission_channel: Mapped[str] = mapped_column(String(32), default="ops_console")  # ops_console | vendor_portal
    review_source: Mapped[str] = mapped_column(String(32), default="auto")  # auto | manual
    reviewed_by_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    versions: Mapped[list["SubmissionVersion"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="SubmissionVersion.version_number"
    )
    runs: Mapped[list["ValidationRun"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="ValidationRun.started_at"
    )
    audit_events: Mapped[list["AuditEvent"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="AuditEvent.event_id"
    )
    resubmission_tokens: Mapped[list["ResubmissionToken"]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    email_deliveries: Mapped[list["EmailDelivery"]] = relationship(
        back_populates="case", cascade="all, delete-orphan", order_by="EmailDelivery.sent_at"
    )


class ResubmissionToken(Base):
    __tablename__ = "resubmission_tokens"

    token_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("onboarding_cases.case_id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["OnboardingCase"] = relationship(back_populates="resubmission_tokens")


class SubmissionVersion(Base):
    __tablename__ = "submission_versions"

    version_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("onboarding_cases.case_id"), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    form_payload_json: Mapped[dict] = mapped_column(JSON)
    diff_from_previous_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["OnboardingCase"] = relationship(back_populates="versions")
    documents: Mapped[list["UploadedDocument"]] = relationship(
        back_populates="version", cascade="all, delete-orphan"
    )


class UploadedDocument(Base):
    __tablename__ = "uploaded_documents"

    doc_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("submission_versions.version_id"), index=True)
    slot_name: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(128))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    storage_provider: Mapped[str] = mapped_column(String(32), default="local")  # local | s3
    storage_key: Mapped[str | None] = mapped_column(String(512), nullable=True)
    storage_path: Mapped[str] = mapped_column(String(512))
    file_bytes: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    classified_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    legibility_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    extracted_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    visual_anomaly_flags_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    version: Mapped["SubmissionVersion"] = relationship(back_populates="documents")


class ValidationRun(Base):
    __tablename__ = "validation_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("onboarding_cases.case_id"), index=True)
    version_id: Mapped[str] = mapped_column(ForeignKey("submission_versions.version_id"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="running")  # running | completed | failed
    final_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    deterministic_findings_json: Mapped[list] = mapped_column(JSON, default=list)
    ai_reasoning_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    outbound_vendor_email_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    internal_alert_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    case: Mapped["OnboardingCase"] = relationship(back_populates="runs")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("onboarding_cases.case_id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("validation_runs.run_id"), index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    stage: Mapped[str] = mapped_column(String(64))
    from_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    actor: Mapped[str] = mapped_column(String(128))
    message: Mapped[str] = mapped_column(Text)
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["OnboardingCase"] = relationship(back_populates="audit_events")


class EmailDelivery(Base):
    __tablename__ = "email_deliveries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("onboarding_cases.case_id"), index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    recipient: Mapped[str] = mapped_column(String(255))
    intended_recipient: Mapped[str] = mapped_column(String(255))
    email_type: Mapped[str] = mapped_column(String(64))  # vendor_approved | vendor_pending | vendor_rejected | internal_compliance_alert | vendor_sla_reminder
    subject: Mapped[str] = mapped_column(String(512))
    provider: Mapped[str] = mapped_column(String(32))  # resend | smtp | log_only
    provider_message_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(32))  # sent | logged | failed
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    html_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    text_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    case: Mapped["OnboardingCase"] = relationship(back_populates="email_deliveries")


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    url: Mapped[str] = mapped_column(String(512))
    description: Mapped[str] = mapped_column(String(255), default="")
    events_json: Mapped[list] = mapped_column(JSON, default=list)
    signing_secret: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    endpoint_id: Mapped[str] = mapped_column(ForeignKey("webhook_endpoints.id"), index=True)
    case_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[dict] = mapped_column(JSON, default=dict)
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    success: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=1)
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VendorMasterRegistry(Base):
    __tablename__ = "vendor_master_registry"

    vendor_code: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    legal_name: Mapped[str] = mapped_column(String(255))
    normalized_legal_name: Mapped[str] = mapped_column(String(255), index=True)
    jurisdiction: Mapped[str] = mapped_column(String(16))
    tax_id: Mapped[str] = mapped_column(String(64), index=True)
    bank_routing_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    bank_account_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iban: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="Active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SanctionsWatchlist(Base):
    __tablename__ = "sanctions_watchlist"

    entry_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    entity_name: Mapped[str] = mapped_column(String(255))
    normalized_name: Mapped[str] = mapped_column(String(255), index=True)
    aliases_json: Mapped[list] = mapped_column(JSON, default=list)
    tax_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    bank_account_number: Mapped[str | None] = mapped_column(String(64), nullable=True)
    iban: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_list: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
