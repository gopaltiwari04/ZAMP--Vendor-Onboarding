# PS-2: Vendor Onboarding — End-to-End Process Map

**Case Study:** Zamp AI Solutions Analyst (2026) — Problem Statement 2 (Operations)  
**Scope:** Automated end-to-end vendor verification from submission intake to final decision (`Approved`, `Pending`, `Rejected`), resubmission handling (`Resubmitted`), immutable audit trail, and outbound communication.  
**Design Principle:** *Deterministic code owns hard policy, math, and state transitions; Multimodal AI owns unstructured extraction, semantic entity matching, forensic cross-referencing, and tailored human communication.*

---

## 1. High-Level Architecture & State Machine

### 1.1 Canonical State Transitions

```mermaid
stateDiagram-v2
    [*] --> Submitted: Vendor submits form + docs (v1)
    Submitted --> Validating: Intake normalized & hashed

    Validating --> Approved: All gates pass & AI consistency clear
    Validating --> Pending: Fixable gaps / expired docs / low OCR confidence (attempts < 3)
    Validating --> Rejected: Fraud signal / sanctions / dup bank / jurisdiction conflict / max attempts (>= 3)

    Pending --> Resubmitted: Vendor submits updated fields or replacement docs (vN+1)
    Resubmitted --> Validating: Delta recorded & full pipeline re-executed

    Approved --> [*]: Vendor Master record created + Welcome email
    Rejected --> [*]: Compliance block logged + Escalation alert + Notice
```

**State Transition Invariants:**
1. **No skipping `Validating`**: Every `Submitted` or `Resubmitted` payload must pass through all pipeline stages sequentially before reaching a decision state.
2. **Terminal `Rejected` Lock**: A `Rejected` case **cannot** be self-resubmitted by the vendor (prevents iterative probing/gaming of fraud or sanctions rules). Only a new case or an explicit compliance escalation review outside self-service can override.
3. **Full Re-validation on `Resubmitted`**: Replacing one document (e.g., uploading a new bank letter) re-runs the entire validation pipeline (not just the single changed doc) so a newly uploaded bank letter cannot silently introduce a new name mismatch or duplicate bank account.
4. **Max Resubmission Guard**: A `Pending` case allows up to **3 resubmissions** (`v1` initial + up to `v4`). Failing validation on the 4th run transitions automatically to `Rejected` (`MAX_RESUBMISSIONS_EXCEEDED`).

---

## 2. Pipeline Execution Flow

```mermaid
flowchart TD
    A["Stage 1: Intake & File Triage<br/>(Form JSON + PDF/Image Docs)"] --> B["Stage 2: Multimodal Classification & Extraction<br/>(Gemini Vision / Structured JSON)"]
    B --> C["Stage 3: Deterministic Rule Gates<br/>(Completeness, Tax/Bank Checksums, Freshness, Sanctions, Dup Bank)"]
    C --> D["Stage 4: AI Semantic & Forensic Reasoning<br/>(Name Normalization, Address/Entity Coherence, Anomaly Synthesis)"]
    D --> E["Stage 5: Deterministic Decision Precedence Engine<br/>(REJECT > PENDING > APPROVED)"]
    E -->|Approved| F1["Stage 6A: Persist Vendor Master + Send Approval Notice"]
    E -->|Pending| F2["Stage 6B: Generate Remediation Checklist + Send Vendor Follow-up"]
    E -->|Rejected| F3["Stage 6C: Log Compliance Block + Internal Fraud Alert + Safe Rejection Notice"]
```

---

## 3. Stage-by-Stage Specification

### Stage 1: Intake & Submission Normalization (`Submitted` -> `Validating`)

| Aspect | Specification |
| :--- | :--- |
| **Inputs** | 1. **Structured Vendor Form**: `legal_name`, `trade_name` (optional), `entity_type` (`corporation`, `llc`, `private_limited`, `partnership`, `sole_proprietorship`), `jurisdiction` (`IN`, `US`, `EU`), `eu_country_code` (if `EU`), `registered_address`, `contact_name`, `contact_email`, `tax_id`, `secondary_tax_id` (e.g., PAN for `IN`), `bank_account_holder_name`, `bank_name`, `bank_routing_code` (IFSC / ABA / BIC), `bank_account_number` (or IBAN), `submission_date`.<br/>2. **Document Bundle** (PDF, PNG, JPG): Required slots by jurisdiction (`tax_doc`, `bank_doc`, `compliance_doc`, optional `dba_doc`).<br/>3. **Reference Stores**: `vendor_master_registry` (existing approved vendors + bank accounts + tax IDs) and `sanctions_watchlist` (OFAC / EU / UN / internal fraud blocklist). |
| **Processing** | - Validate MIME type & magic bytes (PDF, PNG, JPEG; max 15 MB per file).<br/>- Compute **SHA-256 hash** per uploaded file (detects identical re-uploads during resubmission and provides tamper-evident audit fingerprinting).<br/>- Assign immutable `case_id`, `run_id`, and `version` (`v1`, `v2`, ...).<br/>- Normalize whitespace/trim form inputs while preserving raw originals in `audit_events`. |
| **Output & State** | Persists raw submission snapshot -> sets status `Submitted` -> immediately transitions to `Validating` and emits SSE event `stage_started: intake`. |

---

### Stage 2: Multimodal Document Classification & Extraction (AI Step 1 — Gemini API)

| Aspect | Specification |
| :--- | :--- |
| **Why AI Here** | Real vendor uploads vary wildly: native text PDFs, scanned/skewed images, multi-page filings, or mistakenly attached invoices/brochures. Template-based OCR breaks immediately on layout shifts. |
| **Inputs** | Raw uploaded document bytes (PDF / PNG / JPG) + declared upload slot (`tax_doc`, `bank_doc`, `compliance_doc`, `dba_doc`) + declared `jurisdiction`. |
| **Extraction Actions** | Gemini multimodal call (`response_schema` enforced via Pydantic) performs three tasks per document:<br/>1. **Actual Document Classification**: Identifies true document type (`GST_CERTIFICATE`, `PAN_CARD`, `IRS_W9`, `EU_VAT_CERT`, `BANK_VERIFICATION_LETTER`, `CANCELLED_CHEQUE`, `INSURANCE_COI`, `COMPLIANCE_CERT`, `DBA_REGISTRATION`, `INVOICE_WRONG_DOC`, `UNRELATED_OR_BLANK`, `UNREADABLE`).<br/>2. **Legibility & Visual Integrity Check**: Outputs `legibility_score` (`0.0–1.0`) and `visual_anomaly_flags` (e.g., `blurry_scan`, `cropped_page`, `missing_signature`, `specimen_watermark`, `altered_font_or_overlay`, `redacted_account_digits`).<br/>3. **Structured Field Extraction + Grounded Evidence**: Extracts `legal_name`, `trade_name`, `entity_type_hint`, `tax_id`, `secondary_tax_id`, `registration_status`, `address`, `bank_account_holder_name`, `bank_name`, `bank_routing_code`, `bank_account_number`, `iban`, `issue_date`, `expiry_date`, `signature_present`, `signatory_name` — each paired with a `confidence` (`0.0–1.0`) and verbatim `evidence_quote` from the doc. |
| **Outputs** | `ExtractedDocumentResult` per slot, persisted to DB and streamed to the Live Run UI so reviewers can inspect side-by-side `Form Value vs. Extracted Doc Value (Confidence %)`. |

---

### Stage 3: Deterministic Rule Gates (Pure Code — Zero AI Ambiguity)

Every gate evaluates explicit policy rules (documented in [02-policy-and-assumptions.md](file:///c:/Users/tewar/Vendor%20onboarding%20ZAMP/docs/02-policy-and-assumptions.md)) and emits typed `GateFinding(gate_id, severity, code, field, summary, details)`:
- Severities: `PASS` | `WARN` | `PENDING_TRIGGER` | `REJECT_TRIGGER`.

| Gate ID | Gate Name | Exact Checks Performed | Trigger Mapping |
| :--- | :--- | :--- | :--- |
| **G1** | **Completeness, Slot Match & Legibility** | - All mandatory form fields non-blank.<br/>- All 3 mandatory doc categories present for jurisdiction.<br/>- Classified doc type matches upload slot (catches wrong attachments like an invoice uploaded as bank proof).<br/>- `legibility_score >= 0.65` and critical fields `confidence >= 0.75`. | Missing field/doc, wrong doc type, or unreadable/low-confidence critical field -> **`PENDING_TRIGGER`** |
| **G2** | **Jurisdiction & Tax ID Integrity** | - Cross-jurisdiction check: Detects foreign tax ID / IBAN prefix conflicting with `declared_jurisdiction` (e.g., `US` entity providing `DE` IBAN or `IN` GSTIN).<br/>- Format & checksum validation: `IN` GSTIN (regex + state `01–38` + **Mod-36 checksum** + embedded PAN consistency + PAN 4th-char entity check), `US` EIN (regex + valid IRS prefix list; block SSN on corporate entity), `EU` VAT (country-prefix + national VAT pattern). | Cross-jurisdiction conflict or corporate-vs-personal PAN conflict -> **`REJECT_TRIGGER`**<br/>Single-jurisdiction format/checksum typo -> **`PENDING_TRIGGER`** |
| **G3** | **Banking Routing & Account Validation** | - `IN`: IFSC `^[A-Z]{4}0[A-Z0-9]{6}$` + Account `9–18` digits.<br/>- `US`: 9-digit ABA + **ABA Mod-10 checksum** + Account `4–17` digits.<br/>- `EU`: **ISO 13616 IBAN Mod-97-10 checksum** + country code matches declared EU state + BIC country chars match.<br/>- Foreign bank country code vs declared jurisdiction check. | Foreign bank country mismatch -> **`REJECT_TRIGGER`**<br/>Within-jurisdiction routing/IBAN checksum failure -> **`PENDING_TRIGGER`** |
| **G4** | **Document Freshness & Status** | - Reject future-dated docs (`issue_date > eval_date + 1 day`).<br/>- Bank verification letters must be issued within **180 days (6 months)**.<br/>- Compliance / Insurance certificates must have `expiry_date >= eval_date` (warn if `< 30 days` left).<br/>- W-9 must be signed (`signature_present == True`) and dated within **365 days**.<br/>- Tax cert registration status must not be `Cancelled` / `Suspended` / `Revoked`. | Future-dated doc or Cancelled/Revoked tax registration -> **`REJECT_TRIGGER`**<br/>Expired COI, stale bank letter (>180d), unsigned/stale W-9 -> **`PENDING_TRIGGER`**<br/>Expiring <= 30d -> **`WARN`** |
| **G5** | **Watchlist & Duplicate Registry** | - Sanctions check: Exact Tax ID/account or fuzzy entity/signatory name (`>= 0.90` similarity) against `sanctions_watchlist`.<br/>- Duplicate Bank Account: Normalized `(routing, account)` or `IBAN` already active in `vendor_master_registry` under a **different** `tax_id` / entity.<br/>- Duplicate Tax ID: `tax_id` already exists in `vendor_master_registry` for the **same** entity. | Sanctions hit or Duplicate Bank Account across different entities -> **`REJECT_TRIGGER`**<br/>Duplicate active Tax ID (same entity) -> **`PENDING_TRIGGER`** (route to vendor update review rather than creating duplicate record) |
| **G6** | **Exact Cross-Field Consistency** | - Normalized comparison of `form.tax_id` vs `tax_doc.tax_id`, `form.bank_account` vs `bank_doc.bank_account`, `form.routing` vs `bank_doc.routing`.<br/>- Multi-document entity identity check (`tax_doc.tax_id` vs `compliance_doc.tax_id` if present). | Different companies' Tax IDs across uploaded docs -> **`REJECT_TRIGGER`**<br/>Single-field form-vs-doc transcription mismatch -> **`PENDING_TRIGGER`** |

---

### Stage 4: AI Semantic & Forensic Reasoning (AI Step 2 — Gemini API)

| Aspect | Specification |
| :--- | :--- |
| **Why AI Here** | Deterministic string equality fails on legitimate corporate variations (`Pvt. Ltd.` vs `Private Limited`, `&` vs `AND`, `Tech` vs `Technologies`, valid DBA names) AND fails to catch subtle semantic inconsistencies (e.g., mismatched business addresses across states/countries, suspicious document anomalies). |
| **Step 4A: Legal Name & Beneficiary Reasoning** | Deterministic normalizer first strips punctuation/case and expands canonical corporate suffixes. Gemini then evaluates `(form.legal_name, form.trade_name, tax_doc.legal_name, tax_doc.trade_name, bank_doc.account_holder_name, compliance_doc.holder_name, entity_type)` and assigns one explicit verdict:<br/>- `EXACT_OR_SUFFIX_EQUIVALENT` -> `PASS`<br/>- `MINOR_LEXICAL_VARIANT` (e.g., `Technologies` vs `Tech` with matching Tax ID & address) -> `PASS` (with audit note)<br/>- `VERIFIED_DBA_BRIDGE` (trade name submitted, legal name on tax/bank docs, corroborated by DBA cert or GST Trade Name) -> `PASS`<br/>- `UNVERIFIED_TRADE_NAME` (tax & bank docs match each other's legal name, submission used uncorroborated trade name) -> **`PENDING_TRIGGER`**<br/>- `CORPORATE_VS_PERSONAL_MISMATCH` (corporate entity paired with an individual's personal bank account) -> **`REJECT_TRIGGER`**<br/>- `UNRELATED_THIRD_PARTY_BENEFICIARY` (bank account holder is an unrelated company) -> **`REJECT_TRIGGER`** |
| **Step 4B: Cross-Doc Forensic Consistency** | Evaluates semantic coherence across all documents:<br/>- Address consistency (minor formatting diffs pass; same-country city mismatch flags `WARN`/`PENDING_TRIGGER`; cross-country address divergence without explanation flags `REJECT_TRIGGER`).<br/>- Synthesizes `visual_anomaly_flags` (e.g., altered numbers, specimen watermarks on a bank letter, timeline impossibilities like bank letter predating incorporation).<br/>- Produces structured `ForensicFinding[]` + plain-English `reasoning_summary`. |

---

### Stage 5: Decision Precedence & State Transition (`Validating` -> `Approved | Pending | Rejected`)

Code—not the LLM—executes the final state transition using a strict **Precedence Hierarchy**:

1. **Check `REJECT_TRIGGER`s**: If `count(REJECT_TRIGGER) > 0` OR `resubmission_count >= 3` with unresolved issues -> transition to **`Rejected`**.
2. **Check `PENDING_TRIGGER`s**: Else if `count(PENDING_TRIGGER) > 0` -> transition to **`Pending`**.
3. **Otherwise**: Transition to **`Approved`**.
   - On `Approved`: Create/activate record in `vendor_master_registry`, assign `vendor_code` (e.g., `VND-2026-0042`), mark compliance warnings if any doc expires within 30 days.

---

### Stage 6: Outbound Communication & Audit Trail

| Outcome | Vendor-Facing Communication | Internal Procurement / Risk Output |
| :--- | :--- | :--- |
| **`Approved`** | **Welcome & Payment-Ready Confirmation Email**: Confirms onboarding approval, provides `vendor_code`, payment currency/rail confirmation, and any upcoming compliance renewal reminder (`WARN` items). | Full audit log + Vendor Master entry + searchable run record on Ops Dashboard. |
| **`Pending`** | **Action-Required Remediation Email**: Plain-English explanation of *every* failing check, itemized `fix_checklist[]` (e.g., *"1. Upload Bank Verification Letter issued within last 180 days; uploaded letter was dated 2025-11-01"*, *"2. Correct US ABA routing number checksum"*), and a **1-click Resubmit link** showing attempt count (`Attempt 1 of 3`). | Run tagged `Pending — Awaiting Vendor` with SLA clock and exact pending gates highlighted. |
| **`Rejected`** | **Compliant Rejection Notice (Anti-Tipping-Off Policy)**:<br/>- If triggered by fraud/sanctions/duplicate bank account: Neutral compliance policy rejection notice (*"Unable to verify entity and beneficiary banking eligibility under vendor risk policy"*) — **does not reveal specific fraud detection heuristics or watchlist details** to potential attackers.<br/>- If triggered by max resubmissions or structural jurisdiction mismatch: Factual notice explaining why self-service onboarding is closed and providing compliance contact channel. | **High-Priority Internal Fraud / Compliance Escalation Alert**: Full forensic breakdown naming exact `REJECT_TRIGGER` codes, conflicting vendor IDs, side-by-side evidence quotes, and SHA-256 document hashes. |

---

## 4. Resubmission Flow (`Pending` -> `Resubmitted` -> `Validating`)

1. Vendor (or demo operator) opens a `Pending` case and clicks **Resubmit / Fix Submission**.
2. UI pre-fills prior form values and highlights only the failing fields / document slots.
3. Vendor edits fields and/or uploads replacement document(s).
4. Backend creates `SubmissionVersion v(N+1)`:
   - Computes **Field & File Diff** against `vN` (using field comparison + SHA-256 file hashes to verify whether a replacement file is genuinely new or the exact same rejected file re-uploaded!).
   - Re-uploading the exact same stale/wrong file hash without change triggers an immediate clear `PENDING_TRIGGER` (`UNCHANGED_REJECTED_DOCUMENT`).
   - Transitions `Pending` -> `Resubmitted` -> `Validating` and executes Stages 1–6 cleanly.

---

## 5. Planned Demo & Test Scenarios (Happy Path + 4 Non-Trivial Edge Cases)

| Scenario | Entity & Jurisdiction | Core Trigger(s) Tested | Expected Decision & Demo Value |
| :--- | :--- | :--- | :--- |
| **Happy Path** | **Meridian Precision Components Pvt. Ltd.** (`IN`) | Valid GSTIN (Mod-36 pass) + PAN (`C` Company) + IFSC + fresh Bank Letter (45 days) + active ISO Cert + name normalization (`Pvt. Ltd.` vs `PRIVATE LIMITED`). | **`Approved`** — Proves clean end-to-end extraction, normalization, and Vendor Master activation. |
| **Edge Case 1** *(Fixable + Resubmission Loop)* | **BrightScale Logistics** (`US`) | Multi-issue fixable bundle: (1) Invoice mistakenly attached in Bank Proof slot; (2) Expired Insurance COI; (3) Submission uses trade name `BrightScale Logistics` while W-9 shows `BrightScale Freight Systems LLC` with no DBA cert. | **`Pending` -> `Resubmitted` -> `Approved`** — Live demo fixes docs/DBA in UI and re-runs pipeline to green approval. |
| **Edge Case 2** *(Subtle Payment Fraud)* | **Summit Advisory LLC** (`US`) | Clean W-9 & valid COI, *but* Bank Letter lists personal/unrelated account holder `"Carter Holdings"` AND ABA + Account matches an already-onboarded vendor (`BlueRidge Consulting Inc.`) in `vendor_master_registry`. | **`Rejected`** — Looks clean on surface; caught by duplicate bank account & beneficiary mismatch; demonstrates anti-tipping-off email vs detailed internal alert. |
| **Edge Case 3** *(Cross-Jurisdiction & Identity Conflict)* | **Kestrel Tech Solutions Pvt. Ltd.** (`IN`) | Form declares India + valid-syntax GSTIN, *but* uploaded GST cert shows a **different embedded PAN** belonging to a personal entity (`P` in 4th char) AND bank doc contains a German IBAN (`DE89...`). | **`Rejected`** — Catches subtle cross-document identity forgery and jurisdiction conflict. |
| **Edge Case 4** *(Scanned Image + Checksum Typo)* | **Northstar Cloud Systems Inc.** (`US`) | Rotated/noisy scanned image bank letter + single-digit ABA routing checksum failure (`021000022` instead of `021000021`) + unsigned W-9. | **`Pending`** — Proves multimodal scanned PDF/image handling, mathematical ABA checksum catching silent typos, and precise vendor remediation instructions. |
