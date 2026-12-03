export type CaseStatus =
  | "Submitted"
  | "Validating"
  | "Approved"
  | "Pending"
  | "Rejected"
  | "Resubmitted";

export type FindingSeverity = "PASS" | "WARN" | "PENDING_TRIGGER" | "REJECT_TRIGGER";
export type ReviewAction = "manual_approve" | "request_clarification" | "confirm_reject" | "add_note";

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  organization_name: string;
  role: "ops_admin" | "compliance_reviewer";
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AuthResponse {
  user: UserOut;
  access_token: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  environment?: string;
  gemini_configured: boolean;
  gemini_model: string;
  primary_model?: string;
  gemini_fallback_models?: string[];
  fallback_models?: string[];
  fixtures_ready?: boolean;
  database_backend: "postgres" | "sqlite";
  storage_backend?: "s3" | "local";
  email_mode?: string;
  demo_login_enabled?: boolean;
  demo_tools_enabled?: boolean;
}

export interface VendorFormPayload {
  legal_name: string;
  trade_name: string | null;
  entity_type: string;
  jurisdiction: string;
  eu_country_code: string | null;
  registered_address: string;
  contact_name: string;
  contact_email: string;
  tax_id: string;
  secondary_tax_id: string | null;
  bank_account_holder_name: string;
  bank_name: string;
  bank_routing_code: string;
  bank_account_number: string;
  submission_date?: string | null;
  gst_exempt?: boolean;
  website_hp?: string | null;
}

export interface GateFinding {
  gate_id: string;
  gate_name: string;
  severity: FindingSeverity;
  code: string;
  field?: string | null;
  summary: string;
  details?: Record<string, unknown>;
}

export interface ExtractedFieldValue {
  value: string | null;
  confidence: number;
  evidence_quote?: string | null;
}

export interface ExtractedDocumentData {
  slot_name: string;
  classified_type: string;
  legibility_score: number;
  visual_anomaly_flags: string[];
  legal_name: ExtractedFieldValue;
  trade_name: ExtractedFieldValue;
  entity_type_hint: ExtractedFieldValue;
  tax_id: ExtractedFieldValue;
  secondary_tax_id: ExtractedFieldValue;
  registration_status: ExtractedFieldValue;
  address: ExtractedFieldValue;
  bank_account_holder_name: ExtractedFieldValue;
  bank_name: ExtractedFieldValue;
  bank_routing_code: ExtractedFieldValue;
  bank_account_number: ExtractedFieldValue;
  iban: ExtractedFieldValue;
  issue_date: ExtractedFieldValue;
  expiry_date: ExtractedFieldValue;
  signature_present: boolean | null;
  signatory_name: ExtractedFieldValue;
  extraction_notes: string;
}

export interface DocumentSummary {
  doc_id: string;
  slot_name: string;
  filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  storage_provider?: string;
  classified_type: string | null;
  legibility_score: number | null;
  extracted_json: ExtractedDocumentData | null;
  visual_anomaly_flags_json: string[] | null;
}

export interface AIReasoningResult {
  name_match_verdict: string;
  name_match_confidence: number;
  name_match_explanation: string;
  address_consistent: boolean;
  address_severity: FindingSeverity;
  address_explanation: string;
  forensic_findings: Array<{
    category: string;
    severity: FindingSeverity;
    code: string;
    summary: string;
    evidence: string;
  }>;
  reasoning_summary: string;
}

export interface OutboundEmailDraft {
  subject: string;
  to_email: string;
  cc_internal: string[];
  body_markdown: string;
  action_items: string[];
}

export interface InternalEscalationAlert {
  severity: "HIGH" | "CRITICAL";
  subject: string;
  trigger_codes: string[];
  forensic_summary: string;
  recommended_action: string;
}

export interface EmailDeliveryOut {
  id: string;
  case_id: string;
  run_id: string | null;
  recipient: string;
  intended_recipient: string;
  email_type: string;
  subject: string;
  provider: string;
  provider_message_id: string | null;
  status: "sent" | "logged" | "failed";
  error_message: string | null;
  sent_at: string;
}

export interface ValidationRunOut {
  run_id: string;
  version_id: string;
  status: string;
  final_decision: string | null;
  deterministic_findings_json: GateFinding[];
  ai_reasoning_json: AIReasoningResult | null;
  ai_summary: string | null;
  outbound_vendor_email_json: OutboundEmailDraft | null;
  internal_alert_json: InternalEscalationAlert | null;
  error_message: string | null;
  started_at: string;
  completed_at: string | null;
}

export interface AuditEventOut {
  event_id: number;
  case_id: string;
  run_id: string;
  event_type: string;
  stage: string;
  from_state: string | null;
  to_state: string | null;
  actor: string;
  message: string;
  details_json: Record<string, unknown>;
  timestamp: string;
}

export interface VersionDetailOut {
  version_id: string;
  version_number: number;
  form_payload_json: VendorFormPayload;
  diff_from_previous_json: {
    field_changes?: Record<string, { from: unknown; to: unknown }>;
    document_changes?: Record<string, { from_hash: string | null; to_hash: string; filename: string }>;
  } | null;
  submitted_at: string;
  documents: DocumentSummary[];
}

export interface CaseSummaryOut {
  case_id: string;
  status: CaseStatus;
  current_version: number;
  resubmission_count: number;
  declared_jurisdiction: string;
  eu_country_code: string | null;
  legal_name: string;
  trade_name: string | null;
  entity_type: string;
  contact_email: string;
  vendor_code: string | null;
  submission_channel?: string;
  review_source?: string;
  reviewed_by_email?: string | null;
  reviewed_at?: string | null;
  latest_run_id: string | null;
  latest_decision: string | null;
  latest_run_duration_ms?: number | null;
  created_at: string;
  updated_at: string;
}

export interface CaseDetailOut extends CaseSummaryOut {
  pii_masked?: boolean;
  versions: VersionDetailOut[];
  runs: ValidationRunOut[];
  audit_events: AuditEventOut[];
  email_deliveries?: EmailDeliveryOut[];
}

export interface RevealedPIIOut {
  case_id: string;
  tax_id: string | null;
  secondary_tax_id: string | null;
  bank_routing_code: string | null;
  bank_account_number: string | null;
  iban: string | null;
  documents_extracted: Record<string, ExtractedDocumentData>;
}

export interface CaseCreatedResponse {
  case_id: string;
  run_id: string;
  version_number: number;
  status: string;
  stream_url: string;
  stream_token?: string | null;
}

export interface DemoPresetFileMeta {
  filename: string;
  mime_type: string;
  download_url: string;
}

export interface DemoPreset {
  id: string;
  name: string;
  short_label: string;
  description: string;
  jurisdiction: string;
  expected_decision: string;
  is_resubmission_preset: boolean;
  form_payload: VendorFormPayload;
  files: Record<string, DemoPresetFileMeta>;
}

export interface RegistryResponse {
  vendor_master_registry: Array<{
    vendor_code: string;
    case_id: string | null;
    legal_name: string;
    jurisdiction: string;
    tax_id: string;
    bank_routing_code: string | null;
    bank_account_number: string | null;
    iban: string | null;
    status: string;
  }>;
  sanctions_watchlist: Array<{
    entry_id: string;
    entity_name: string;
    aliases: string[];
    tax_id: string | null;
    bank_account_number: string | null;
    source_list: string;
    reason: string;
    active: boolean;
  }>;
}

export interface WebhookEndpointOut {
  id: string;
  url: string;
  description: string;
  events: string[];
  is_active: boolean;
  created_by: string;
  created_at: string;
}

export interface WebhookDeliveryOut {
  id: string;
  endpoint_id: string;
  case_id: string | null;
  event_type: string;
  http_status: number | null;
  success: boolean;
  error_message: string | null;
  attempt_count: number;
  delivered_at: string;
}

export interface PortalResubmitInfoOut {
  case_id: string;
  legal_name: string;
  trade_name: string | null;
  entity_type: string;
  declared_jurisdiction: string;
  eu_country_code: string | null;
  resubmission_count: number;
  max_resubmissions: number;
  attempts_remaining: number;
  expires_at: string;
  safe_form_payload: VendorFormPayload;
  pending_action_items: Array<{ code: string; field: string | null; summary: string }>;
  uploaded_slots: Array<{ slot_name: string; filename: string; action_required: boolean }>;
}

export interface PortalRunStatusOut {
  case_id: string;
  run_id: string;
  status: string;
  run_status: string;
  final_decision: string | null;
  vendor_code: string | null;
  pending_action_items: Array<{ code: string; field: string | null; summary: string }>;
  vendor_message: string;
  resubmit_token: string | null;
  error_message: string | null;
}
