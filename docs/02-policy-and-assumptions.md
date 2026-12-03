# PS-2: Vendor Onboarding — Explicit Policy & Assumptions

**Purpose:** Resolve operational ambiguity intentionally before implementation and serve as an authoritative policy reference during the live Zamp ASA pitch. Every rule below maps directly to a deterministic gate or structured AI check in code.

---

## 1. Supported Jurisdictions, Tax IDs & Banking Formats

Only three primary jurisdictions are supported in v1 (**India**, **United States**, **European Union**). Submissions declaring any unsupported country or mixing identifiers across jurisdictions are explicitly routed according to Section 4.

### 1.1 India (`IN`)

| Identifier | Format / Regex | Deterministic Validation Rules |
| :--- | :--- | :--- |
| **GSTIN** *(Mandatory unless GST-exempt sole prop)* | `^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$` (15 chars) | 1. State prefix `01`–`38` valid.<br/>2. Chars `3–12` must form a valid **PAN** and match `secondary_tax_id` (if PAN provided).<br/>3. Char `15` must pass **GSTIN Mod-36 check-digit algorithm**.<br/>4. Char `6` (4th char of embedded PAN) checked against `entity_type`: `C`=Company, `F`=Firm/LLP, `P`=Individual/Sole Prop. Submitting a `P` (Personal) PAN for a `Private Limited` / `Corporation` triggers a **Company-vs-Personal Entity Conflict**. |
| **PAN** *(Secondary / Standalone if GST-exempt)* | `^[A-Z]{5}[0-9]{4}[A-Z]{1}$` (10 chars) | Validated for format + 4th-character entity-type alignment (`C`, `F`, `P`, `H`, `T`). |
| **IFSC** *(Banking Routing)* | `^[A-Z]{4}0[A-Z0-9]{6}$` (11 chars) | 5th character strictly `0` (RBI standard); first 4 chars alpha bank code. |
| **Bank Account Number** | `^[0-9]{9,18}$` | Stripped of spaces/hyphens; must be 9–18 numeric digits. |
| **Mandatory Documents** | 1. GST Registration Certificate (or PAN Card if exempt)<br/>2. Bank Verification Letter or Cancelled Cheque<br/>3. Compliance / Registration Doc (COI, Certificate of Incorporation, MSME/Udyam, or ISO Cert) | |

### 1.2 United States (`US`)

| Identifier | Format / Regex | Deterministic Validation Rules |
| :--- | :--- | :--- |
| **EIN** *(Employer Identification Number)* | `^[0-9]{2}-?[0-9]{7}$` (normalized `XX-XXXXXXX`) | 1. Cannot use invalid/unassigned IRS 2-digit prefixes (`00`, `07`, `08`, `09`, `17`, `18`, `19`, `28`, `29`, `49`, `69`, `70`, `78`, `79`, `89`, `96`, `97`).<br/>2. Must **not** resemble SSN formatting (`XXX-XX-XXXX`) when `entity_type` is `corporation` or `llc`. |
| **ABA Routing Number** | `^[0-9]{9}$` | Must pass **ABA Mod-10 Checksum**:<br/>`(3*(d1+d4+d7) + 7*(d2+d5+d8) + 1*(d3+d6+d9)) mod 10 == 0`. |
| **Bank Account Number** | `^[0-9]{4,17}$` | Stripped of spaces/hyphens; 4–17 digits. |
| **Mandatory Documents** | 1. Signed & dated **IRS Form W-9** (or IRS CP-575 notice)<br/>2. Bank Verification Letter or Voided Check<br/>3. Certificate of Insurance (**COI / ACORD 25**) or SOC 2 / Good Standing Cert | |

### 1.3 European Union (`EU`)

*Supported Member State Scope in v1: `DE` (Germany), `FR` (France), `NL` (Netherlands), `IE` (Ireland), `ES` (Spain), `IT` (Italy), plus standard EU IBAN/VAT cross-checks.*

| Identifier | Format / Regex | Deterministic Validation Rules |
| :--- | :--- | :--- |
| **EU VAT Number** | 2-char EU country prefix + national syntax:<br/>- `DE`: `^DE[0-9]{9}$`<br/>- `FR`: `^FR[A-HJ-NP-Z0-9]{2}[0-9]{9}$`<br/>- `NL`: `^NL[0-9]{9}B[0-9]{2}$`<br/>- `IE`: `^IE([0-9]{7}[A-Z]{1,2}\|[0-9][A-Z+*][0-9]{5}[A-Z])$`<br/>- `ES`: `^ES[A-Z0-9][0-9]{7}[A-Z0-9]$`<br/>- `IT`: `^IT[0-9]{11}$` | 2-letter VAT country prefix **must match** `eu_country_code`. |
| **IBAN** | `^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$` | 1. Must pass **ISO 13616 Mod-97-10 Checksum** (`int(rearranged) % 97 == 1`).<br/>2. Country prefix (chars `1–2`) must match `eu_country_code` (exceptions require explicit cross-border SEPA justification -> flagged `PENDING` for verification). |
| **BIC / SWIFT** | `^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$` (8 or 11 chars) | Chars `5–6` (ISO-3166 country code) must match `eu_country_code`. |
| **Mandatory Documents** | 1. Official EU VAT Registration Certificate<br/>2. Bank Confirmation Letter / RIB<br/>3. Commercial Register Extract / Liability Insurance or GDPR/ISO Compliance Cert | |

---

## 2. Legal Entity Name-Matching Policy & Tolerance

Payment fraud frequently hides behind subtle beneficiary name mismatches, while legitimate companies frequently write `"Pvt. Ltd."` on a form and `"PRIVATE LIMITED"` on a bank account. Our policy defines a **4-tier boundary**:

| Tier | Scenario & Example | Policy Rule | Outcome |
| :--- | :--- | :--- | :--- |
| **Tier 1: Deterministic Normalized Equivalence** | `"Meridian Precision Pvt. Ltd."` vs `"MERIDIAN PRECISION PRIVATE LIMITED"`<br/>`"Apex & Co., LLC"` vs `"APEX AND CO LLC"` | Case-insensitive normalization; strip punctuation/periods/commas; standardize `&` <-> `AND`; map canonical corporate suffixes (`pvt ltd` -> `private limited`, `ltd` -> `limited`, `inc` -> `incorporated`, `llc` -> `limited liability company`, `gmbh`, `sas`, `bv`, `llp`). | **`PASS`** |
| **Tier 2: Semantic / Abbreviation Equivalence (AI-Verified)** | `"Northstar Tech Inc"` vs `"Northstar Technologies Incorporated"`<br/>`"Vanguard Cloud Solutions"` vs `"Vanguard Cloud Solns Pvt Ltd"` | Token overlap >= `0.75` AND AI reasoning confirms core brand tokens match with **no conflicting distinctive words**, **same Tax ID**, and **consistent address**. | **`PASS`** *(logged with audit note)* |
| **Tier 3: Trade Name / DBA Bridge** | Submission: `"BrightScale Logistics"`<br/>Tax & Bank Docs: `"BrightScale Freight Systems LLC"` | **Sub-case A (Corroborated):** A DBA / Fictitious Business Name certificate or official Tax Cert Trade-Name field explicitly bridges the two names.<br/>**Sub-case B (Uncorroborated):** Tax & Bank docs agree on the legal name, but submission used an undocumented trade name. | **Sub-case A:** **`PASS`**<br/>**Sub-case B:** **`PENDING`** *(Request DBA certificate or resubmission under exact legal name)* |
| **Tier 4: Material Mismatch / Personal or Third-Party Account** | **Personal:** Corp `"Summit Advisory LLC"` submitting Bank Letter under `"John Carter"`<br/>**Third-Party:** `"Summit Advisory LLC"` submitting Bank Letter under `"Omega Marketing Services Inc."` | Corporate entities (`LLC`, `Inc`, `Pvt Ltd`, `GmbH`, etc.) **cannot** settle to an individual's personal bank account or an unrelated third-party legal entity. *(Sole Proprietorships are permitted to match an individual owner's name ONLY if `entity_type == sole_proprietorship` AND tax ID matches personal/sole-prop designation, e.g., PAN 4th char `P` or sole-prop W-9).* | **`REJECTED`** *(Payment diversion / beneficiary fraud risk)* |

---

## 3. Document Freshness & Temporal Integrity Windows

All date comparisons use the evaluation date (`UTC today` or simulated `evaluation_date` if pinned for deterministic regression tests):

| Document Type | Freshness / Validity Window | Near-Expiry / Stale Threshold | Violation Outcome |
| :--- | :--- | :--- | :--- |
| **Bank Verification Letter / Bank Statement Header** | Must be issued within **180 days (6 months)** prior to submission.<br/>*(Assumption rationale: 6 months balances vendor convenience against stale/closed account risk better than 12 months.)* | `> 180 days` old or missing issue date. | **`PENDING`** *(Request current bank letter)* |
| **Cancelled Cheque / Voided Check** | No issue date required; must display printed account holder name, routing/IFSC, and account number clearly without `"CLOSED"` or `"INVALID"` markings. | Handwritten-only account details or unreadable MICR/account block. | **`PENDING`** |
| **Compliance / Insurance Certificate (COI, ISO, SOC 2)** | Must **not be expired** (`expiry_date >= eval_date`). | - `0 <= days_remaining <= 30`: **`PASS` with `WARN`** (triggers renewal reminder).<br/>- `expiry_date < eval_date` or missing expiry date: **`PENDING`**. | **`PENDING`** *(if expired)* |
| **IRS Form W-9 / Signed Tax Declaration** | Must be **signed** (`signature_present == True`) and dated within **365 days (12 months)**. | Unsigned W-9 or signature date `> 365 days` old. | **`PENDING`** |
| **Tax Registration Certificate (GST / VAT / CP-575)** | Permanent registration docs do not expire by age unless an explicit `valid_until` date is expired or status reads `Cancelled` / `Suspended` / `Inactive`. | Status = `Cancelled` / `Suspended` / `Inactive`. | **`REJECTED`** *(Inactive registration)* |
| **Any Document — Future-Dated** | `issue_date <= eval_date + 1 day` (1-day global timezone tolerance). | `issue_date > eval_date + 1 day`. | **`REJECTED`** *(Document tampering / fabrication signal)* |

---

## 4. Decision Thresholds & Precedence Matrix (`Approved` vs. `Pending` vs. `Rejected`)

When multiple issues exist in a single run, **Precedence is strictly `REJECTED` > `PENDING` > `APPROVED`**:
- **One `REJECT_TRIGGER` always forces `Rejected`**, even if other checks are `Pending` or `Pass` (all findings remain visible in the audit log).
- **Zero `REJECT_TRIGGER`s and >= 1 `PENDING_TRIGGER` forces `Pending`**.
- **Zero `REJECT_TRIGGER`s and zero `PENDING_TRIGGER`s yields `Approved`**.

### 4.1 Triggers for `REJECTED` (Hard Stops)

| Trigger Code | Condition | Why Rejected (Not Pending) |
| :--- | :--- | :--- |
| `SANCTIONS_WATCHLIST_HIT` | Entity name, alias, signatory, tax ID, or bank account matches OFAC / EU / UN / internal blocklist (`>= 0.90` fuzzy score or exact ID match). | Mandatory legal/AML compliance stop. |
| `DUPLICATE_BANK_ACCOUNT` | Normalized `(routing, account)` or `IBAN` is already active in `vendor_master_registry` under a **different** legal entity / Tax ID. | High-confidence Vendor Impersonation / BEC payment diversion indicator. |
| `NAME_MISMATCH_CORPORATE_PERSONAL` | Corporate entity (`Pvt Ltd`, `LLC`, `Inc`, `GmbH`, etc.) submits a bank account held in an individual's personal name. | Payment fraud / mule account policy violation. |
| `NAME_MISMATCH_THIRD_PARTY` | Bank account holder belongs to an unrelated third-party company (failed normalized + AI equivalence + no DBA link). | Unauthorized third-party settlement risk. |
| `JURISDICTION_CONFLICT` | Declared jurisdiction conflicts with identifier/document country (e.g., `US` entity with `DE` IBAN or `IN` GSTIN; or `EU` country ≠ VAT/IBAN country). | Offshore diversion / shell entity structural contradiction. |
| `CROSS_DOC_IDENTITY_CONFLICT` | Two submitted documents belong to different legal entities/Tax IDs, OR GSTIN embedded PAN ≠ PAN card, OR PAN 4th char `P` used for `Private Limited`. | Fabricated or mixed-entity document bundle. |
| `DOCUMENT_TAMPERING_SIGNAL` | Future-dated official letter, explicitly `Cancelled`/`Revoked` tax registration, or Gemini detects overlaid/edited account numbers or `SPECIMEN` fraud markers. | Forgery / document integrity failure. |
| `UNSUPPORTED_JURISDICTION` | Vendor declares a country outside `{IN, US, EU}` in v1. | Outside operational compliance coverage (routed out cleanly with explicit reason). |
| `MAX_RESUBMISSIONS_EXCEEDED` | Vendor has exhausted **3 resubmissions** (`v4` still fails validation). | Prevents indefinite review loops and iterative rule-probing. |

### 4.2 Triggers for `PENDING` (Soft, Fixable Stops)

| Trigger Code | Condition | Vendor Remediation Path |
| :--- | :--- | :--- |
| `MISSING_REQUIRED_FIELD_OR_DOC` | Incomplete form fields or missing one of the 3 mandatory jurisdiction documents. | Upload missing document / complete missing field. |
| `WRONG_DOCUMENT_ATTACHED` | AI classifier detects uploaded file doesn't match slot (e.g., invoice uploaded instead of bank letter). | Replace with correct document type. |
| `LOW_EXTRACTION_CONFIDENCE` | Blurry scan, cropped photo, or `legibility_score < 0.65` or critical field `confidence < 0.75`. | Upload high-resolution, uncropped scan/PDF. |
| `TAX_OR_BANK_CHECKSUM_ERROR` | Within the *correct* declared jurisdiction, Tax ID or ABA/IBAN/IFSC fails syntax or checksum (e.g., single-digit typo). | Correct digit typo or upload clearer document. |
| `FORM_DOC_TRANSCRIPTION_MISMATCH` | Form entry has a minor 1–2 char transcription discrepancy vs. valid uploaded document for the same entity. | Align form input with official document. |
| `STALE_OR_EXPIRED_DOCUMENT` | Bank letter `> 180 days`, Insurance/Compliance cert expired (`< eval_date`), or W-9 unsigned / `> 365 days`. | Upload fresh/signed/renewed document. |
| `UNVERIFIED_TRADE_NAME` | Tax & bank docs agree on legal name, but submission uses an undocumented Trade Name / DBA. | Upload DBA registration or resubmit with legal name. |
| `DUPLICATE_ACTIVE_VENDOR` | Exact same `tax_id` already exists in `vendor_master_registry` for the **same** legal entity. | Confirm whether request is a bank/profile update rather than net-new onboarding. |
| `UNCHANGED_RESUBMISSION_FILE` | On `Resubmitted`, SHA-256 hash matches the previously failed document with no fix. | Upload the updated document rather than re-submitting the stale file. |

---

## 5. Key Operational Assumptions (Quick-Reference for Live Pitch)

1. **Simulated External Registries with Real Validation Math:** Since live government APIs (IRS TIN Match, GSTN portal, VIES, live OFAC feed) require commercial licensing/OAuth, our system runs **real mathematical checksum validation** (GSTIN Mod-36, ABA Mod-10, ISO-13616 IBAN Mod-97-10) and queries local PostgreSQL/seeded `vendor_master_registry` and `sanctions_watchlist` tables designed behind clean adapter interfaces so real APIs can drop in seamlessly.
2. **Anti-Tipping-Off Rejection Messaging:** When rejecting for fraud signals (`DUPLICATE_BANK_ACCOUNT`, `SANCTIONS_WATCHLIST_HIT`, `DOCUMENT_TAMPERING_SIGNAL`), outbound vendor emails never expose exact fraud heuristics; full forensic details go exclusively to the internal Procurement/Risk view.
3. **Human-in-the-Loop Philosophy:** Straight-through automation (`Approved`) occurs only when 100% of deterministic gates and AI semantic checks pass at high confidence (`>= 0.75`). Any uncertainty defaults safely to `Pending` rather than silent approval — eliminating the "Friday afternoon tired AP mistake" highlighted in the brief.
4. **No Silent Self-Correction:** Even if an uploaded certificate clearly shows the right EIN while the vendor typed a typo in the form, we mark `Pending` (`FORM_DOC_TRANSCRIPTION_MISMATCH`) rather than silently mutating the vendor's submitted form — preserving strict audit integrity.
