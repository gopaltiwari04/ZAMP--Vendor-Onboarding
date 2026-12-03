"""Initial production schema across auth, onboarding, email, webhooks, and registries.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-01
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=False),
        sa.Column("organization_name", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "onboarding_cases",
        sa.Column("case_id", sa.String(length=64), primary_key=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("current_version", sa.Integer(), nullable=False),
        sa.Column("resubmission_count", sa.Integer(), nullable=False),
        sa.Column("declared_jurisdiction", sa.String(length=16), nullable=False),
        sa.Column("eu_country_code", sa.String(length=8), nullable=True),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("trade_name", sa.String(length=255), nullable=True),
        sa.Column("entity_type", sa.String(length=64), nullable=False),
        sa.Column("contact_email", sa.String(length=255), nullable=False),
        sa.Column("vendor_code", sa.String(length=64), nullable=True),
        sa.Column("submission_channel", sa.String(length=32), nullable=False, server_default="ops_console"),
        sa.Column("review_source", sa.String(length=32), nullable=False, server_default="auto"),
        sa.Column("reviewed_by_email", sa.String(length=255), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reminder_sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_onboarding_cases_status", "onboarding_cases", ["status"])
    op.create_index("ix_onboarding_cases_jurisdiction", "onboarding_cases", ["declared_jurisdiction"])
    op.create_index("ix_onboarding_cases_legal_name", "onboarding_cases", ["legal_name"])

    op.create_table(
        "resubmission_tokens",
        sa.Column("token_id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("onboarding_cases.case_id"), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_resubmission_tokens_case_id", "resubmission_tokens", ["case_id"])
    op.create_index("ix_resubmission_tokens_token_hash", "resubmission_tokens", ["token_hash"], unique=True)

    op.create_table(
        "submission_versions",
        sa.Column("version_id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("onboarding_cases.case_id"), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("form_payload_json", sa.JSON(), nullable=False),
        sa.Column("diff_from_previous_json", sa.JSON(), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_submission_versions_case_id", "submission_versions", ["case_id"])

    op.create_table(
        "uploaded_documents",
        sa.Column("doc_id", sa.String(length=64), primary_key=True),
        sa.Column("version_id", sa.String(length=64), sa.ForeignKey("submission_versions.version_id"), nullable=False),
        sa.Column("slot_name", sa.String(length=64), nullable=False),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256_hash", sa.String(length=64), nullable=False),
        sa.Column("storage_provider", sa.String(length=32), nullable=False, server_default="local"),
        sa.Column("storage_key", sa.String(length=512), nullable=True),
        sa.Column("storage_path", sa.String(length=512), nullable=False),
        sa.Column("file_bytes", sa.LargeBinary(), nullable=True),
        sa.Column("classified_type", sa.String(length=64), nullable=True),
        sa.Column("legibility_score", sa.Float(), nullable=True),
        sa.Column("extracted_json", sa.JSON(), nullable=True),
        sa.Column("visual_anomaly_flags_json", sa.JSON(), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_uploaded_documents_version_id", "uploaded_documents", ["version_id"])
    op.create_index("ix_uploaded_documents_sha256_hash", "uploaded_documents", ["sha256_hash"])

    op.create_table(
        "validation_runs",
        sa.Column("run_id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("onboarding_cases.case_id"), nullable=False),
        sa.Column("version_id", sa.String(length=64), sa.ForeignKey("submission_versions.version_id"), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("final_decision", sa.String(length=32), nullable=True),
        sa.Column("deterministic_findings_json", sa.JSON(), nullable=False),
        sa.Column("ai_reasoning_json", sa.JSON(), nullable=True),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.Column("outbound_vendor_email_json", sa.JSON(), nullable=True),
        sa.Column("internal_alert_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_validation_runs_case_id", "validation_runs", ["case_id"])
    op.create_index("ix_validation_runs_version_id", "validation_runs", ["version_id"])

    op.create_table(
        "audit_events",
        sa.Column("event_id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("onboarding_cases.case_id"), nullable=False),
        sa.Column("run_id", sa.String(length=64), sa.ForeignKey("validation_runs.run_id"), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("stage", sa.String(length=64), nullable=False),
        sa.Column("from_state", sa.String(length=32), nullable=True),
        sa.Column("to_state", sa.String(length=32), nullable=True),
        sa.Column("actor", sa.String(length=128), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("details_json", sa.JSON(), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_audit_events_case_id", "audit_events", ["case_id"])
    op.create_index("ix_audit_events_run_id", "audit_events", ["run_id"])

    op.create_table(
        "email_deliveries",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("onboarding_cases.case_id"), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("recipient", sa.String(length=255), nullable=False),
        sa.Column("intended_recipient", sa.String(length=255), nullable=False),
        sa.Column("email_type", sa.String(length=64), nullable=False),
        sa.Column("subject", sa.String(length=512), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_message_id", sa.String(length=255), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("html_body", sa.Text(), nullable=True),
        sa.Column("text_body", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_email_deliveries_case_id", "email_deliveries", ["case_id"])
    op.create_index("ix_email_deliveries_run_id", "email_deliveries", ["run_id"])

    op.create_table(
        "webhook_endpoints",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("url", sa.String(length=512), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("events_json", sa.JSON(), nullable=False),
        sa.Column("signing_secret", sa.String(length=255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "webhook_deliveries",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("endpoint_id", sa.String(length=64), sa.ForeignKey("webhook_endpoints.id"), nullable=False),
        sa.Column("case_id", sa.String(length=64), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("success", sa.Boolean(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_webhook_deliveries_endpoint_id", "webhook_deliveries", ["endpoint_id"])
    op.create_index("ix_webhook_deliveries_case_id", "webhook_deliveries", ["case_id"])

    op.create_table(
        "vendor_master_registry",
        sa.Column("vendor_code", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), nullable=True),
        sa.Column("legal_name", sa.String(length=255), nullable=False),
        sa.Column("normalized_legal_name", sa.String(length=255), nullable=False),
        sa.Column("jurisdiction", sa.String(length=16), nullable=False),
        sa.Column("tax_id", sa.String(length=64), nullable=False),
        sa.Column("bank_routing_code", sa.String(length=32), nullable=True),
        sa.Column("bank_account_number", sa.String(length=64), nullable=True),
        sa.Column("iban", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_vendor_master_registry_norm_name", "vendor_master_registry", ["normalized_legal_name"])
    op.create_index("ix_vendor_master_registry_tax_id", "vendor_master_registry", ["tax_id"])

    op.create_table(
        "sanctions_watchlist",
        sa.Column("entry_id", sa.String(length=64), primary_key=True),
        sa.Column("entity_name", sa.String(length=255), nullable=False),
        sa.Column("normalized_name", sa.String(length=255), nullable=False),
        sa.Column("aliases_json", sa.JSON(), nullable=False),
        sa.Column("tax_id", sa.String(length=64), nullable=True),
        sa.Column("bank_account_number", sa.String(length=64), nullable=True),
        sa.Column("iban", sa.String(length=64), nullable=True),
        sa.Column("source_list", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_sanctions_watchlist_norm_name", "sanctions_watchlist", ["normalized_name"])
    op.create_index("ix_sanctions_watchlist_tax_id", "sanctions_watchlist", ["tax_id"])


def downgrade() -> None:
    op.drop_table("sanctions_watchlist")
    op.drop_table("vendor_master_registry")
    op.drop_table("webhook_deliveries")
    op.drop_table("webhook_endpoints")
    op.drop_table("email_deliveries")
    op.drop_table("audit_events")
    op.drop_table("validation_runs")
    op.drop_table("uploaded_documents")
    op.drop_table("submission_versions")
    op.drop_table("resubmission_tokens")
    op.drop_table("onboarding_cases")
    op.drop_table("users")
