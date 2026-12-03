# VendorGate Ops — Automated B2B Vendor Onboarding & Compliance Platform

> **Case Study:** AI Solutions Analyst (PS-2: Operations — Vendor Onboarding from Submission to Approval)  
> **Live Ops Console & Vendor Portal:** `https://zamp-vector-onboarding.vercel.app/`  
> **Live API Backend:** `https://vendorgate-api-rcmj.onrender.com/api/health`  
> **Independent Tools Attestation:** Built with **zero Zamp or Pace tools, SDKs, or APIs** — 100% open cloud stack (**Next.js 15 + FastAPI + PostgreSQL + Cloudflare R2/S3 + Resend + Google Gemini API**).

**VendorGate Ops** is an end-to-end, dual-portal B2B vendor onboarding SaaS platform that replaces manual procurement inbox reviews and spreadsheet cross-checks with a verifiable **6-stage deterministic + multimodal AI pipeline**. Every vendor submission runs live from document ingestion and OCR/classification through mathematical tax/bank checksums, fraud/watchlist screening, AI entity-name forensics, precedence-locked state transitions, real-time **Server-Sent Events (`SSE`)** streaming, and audited outbound communications.

---

## Architecture & End-to-End Pipeline

```mermaid
flowchart LR
    V["External Vendor (/portal/apply)"] -->|Multipart Form + Docs| API["FastAPI Backend"]
    O["Procurement Ops (/submit)"] -->|Auth Form + Docs| API
    API --> S1["1. Intake & Preprocessor (Magic Bytes, EXIF, Hash)"]
    S1 --> S2["2. Multimodal AI (Gemini 2.5 Flash Extract & Classify)"]
    S2 --> S3["3. Rule Gates G1-G6 (Pure Python Checksums & DB Checks)"]
    S3 --> S4["4. AI Forensics (Entity Name & Address Coherence)"]
    S4 --> S5{"5. Decision Engine (REJECTED > PENDING > APPROVED)"}
    S5 -->|Approved| APP["Vendor Master + Welcome Email + Webhook"]
    S5 -->|Pending <= 3| PEN["Remediation Email + Single-Use Magic Link (/portal/resubmit)"]
    S5 -->|Rejected or >3| REJ["Terminal Lock + Anti-Tipping-Off Email + Risk Alert"]
    PEN -.->|Vendor Self-Resubmits v2/v3| S1
```

### Canonical State Machine
* **`Submitted` → `Validating` → `Approved`**: All deterministic and forensic checks pass. Generates a `VND-YYYY-XXXX` code, activates the supplier in `vendor_master_registry`, dispatches an approval email, and triggers `case.approved` webhooks.
* **`Submitted` → `Validating` → `Pending`**: Fixable omission, wrong attachment, expired certificate, low legibility (`< 0.65`), checksum typo, or unverified DBA. Mints a 7-day, single-use resubmission link (`/portal/resubmit/[token]`) and dispatches an itemized checklist (`Pending` → `Resubmitted` → `Validating`, capped at **3 resubmissions**).
* **`Submitted` / `Validating` → `Rejected`**: Any hard compliance or payment-fraud trigger (OFAC/watchlist match, duplicate bank account colliding with an existing active vendor, corporate entity paired with personal/third-party account, cross-jurisdiction conflict, document tampering, or exceeding 3 resubmissions). Terminal lock blocks self-resubmission.

---

## Deterministic Python vs. Multimodal AI Split

Rather than trusting a single LLM prompt with compliance decisions, **AI handles unstructured extraction/semantics while pure Python enforces math, freshness limits, and final state transitions**:

| Stage | Owner | Core Responsibilities |
| :--- | :--- | :--- |
| **1. Intake & Preprocessing** | Deterministic Python | Validates PDF, PNG, JPEG, and WebP magic bytes (15 MB max), transposes EXIF camera scans, normalizes RGBA/CMYK/WebP → RGB, downscales images > 2400 px, trims PDFs > 8 pages, flags encrypted PDFs as `PASSWORD_PROTECTED_PDF`, hashes via SHA-256, and computes version deltas. |
| **2. Multimodal Document Triage** | Gemini 2.5 Flash *(with fallback chain)* | Classifies true document type (e.g., catching a commercial invoice uploaded in the bank slot as `INVOICE_WRONG_DOC`), detects unsigned W-9s and visual tampering flags, scores legibility (`0.0–1.0`), and extracts fields with confidence scores + verbatim evidence quotes. |
| **3. Policy Gates (`G1–G6`)** | Deterministic Python | **G1:** Completeness, slot match, legibility ≥ 0.65, confidence ≥ 0.75, unchanged resubmission detection.<br>**G2:** `IN` Mod-36 GSTIN + PAN entity-type code (plus GST-exempt sole proprietor PAN-only mode), `US` EIN prefix (rejects corporate SSNs), `EU` member-state VAT prefixes.<br>**G3:** `IN` IFSC (`AAAA0XXXXXX`), `US` ABA Mod-10 routing checksum, `EU` ISO 13616 Mod-97-10 IBAN + BIC alignment.<br>**G4:** Freshness bounds (bank letter ≤ 180d, W-9 ≤ 365d, COI non-expired with ≤ 30d warn, immediate `REJECT` on future-dated docs).<br>**G5:** Watchlist screening (exact Tax ID/account or ≥ 0.90 fuzzy match) + duplicate bank detection against `vendor_master_registry`.<br>**G6:** Form vs. extracted PDF identity verification with **No Silent Self-Correction**. |
| **4. Semantic & Forensic AI** | Gemini 2.5 Flash | 4-tier corporate legal-name equivalence (`Pvt. Ltd.` ↔ `PRIVATE LIMITED`, `&` ↔ `AND`, DBA bridges vs. corporate/personal mismatches), address consistency, and cross-document contradictions. |
| **5. Precedence Engine** | Deterministic Python | Strict **`REJECTED > PENDING > APPROVED`** rule (`1` Reject trigger overrides any Pending items), 3-attempt cap, terminal `Rejected` lock, and Vendor Master activation. |
| **6. Comms & Webhooks** | Gemini + Delivery Service | Drafts tailored vendor emails and delivers via **Resend** (with SMTP fallback). Enforces an **anti-tipping-off policy** on rejections (external notice stays neutral while internal `CRITICAL` alerts log full forensic proof) and dispatches HMAC-signed webhooks. |

---

## Key SaaS & Production Features

* **Dual-Portal Architecture & RBAC:**
  * **Internal Ops Console (`/`, `/submit`, `/cases/[caseId]`, `/registry`, `/policy`, `/settings`):** Secured with **Argon2** password hashing and signed **JWT `HttpOnly` cookies** (+ Bearer header & SSE `?token=` support) across two roles: `ops_admin` and `compliance_reviewer`.
  * **External Vendor Portal (`/portal/apply`, `/portal/resubmit/[token]`):** Unauthenticated, rate-limited (`slowapi`), and honeypot-protected (`website_hp`) supplier intake & single-use magic-link self-resubmission with portal-safe SSE streaming that redacts internal fraud heuristics.
* **PII Masking & Audited Reveal:** Tax IDs, PANs, IBANs, and bank account numbers are masked (`••••8374`) by default in Ops API responses (`GET /api/cases/{case_id}`). Unmasking via **Reveal Full PII (Audited)** calls `POST /api/cases/{case_id}/reveal-pii` and appends an immutable `pii_viewed` audit event.
* **Human-in-the-Loop (HITL) Compliance Overrides:** Authorized reviewers can execute `manual_approve`, `request_clarification`, `confirm_reject`, or `add_note` with mandatory written rationale via `POST /api/cases/{case_id}/review`, tagging cases clearly as `Manual Approved` vs. `Auto-Approved`.
* **Quota Resilience & Cloud Storage:** Automatic Gemini model fallback chain (`gemini-2.5-flash` → `gemini-3.5-flash-lite` → `gemini-3-flash-preview` → `gemini-3.1-flash-lite`) on `429`/`503` quota errors with sticky cooldowns, S3/Cloudflare R2 storage (`boto3`) with local + PostgreSQL `file_bytes` fallback, startup stale-run recovery, and **Alembic** schema migrations (`12` relational tables).
* **Enterprise Integrations & Exports:** Outbound **HMAC-SHA256** webhooks (`X-Webhook-Signature`), one-click **Export Audit JSON**, **Export CSV** for Vendor Master Registry, and `POST /api/cron/send-reminders` (`X-Cron-Secret`) for 48-hour Pending SLA reminders.

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js 15 (`App Router`), React 19, TypeScript, Tailwind CSS, Lucide Icons, native `EventSource` SSE |
| **Backend API** | FastAPI, Python 3.12 (`uv`), Pydantic v2, Uvicorn, SlowAPI rate limiting |
| **AI / Multimodal** | Google GenAI SDK (`google-genai`), structured JSON schemas, configurable model fallback chain |
| **Database & Migrations** | PostgreSQL (Neon / Supabase via `psycopg`) with local SQLite (`PRAGMA foreign_keys=ON`) dev fallback, SQLAlchemy 2.0, Alembic |
| **Storage & Email** | Cloudflare R2 / AWS S3 (`boto3`) + local/DB `file_bytes` fallback; Resend HTTPS API + SMTP fallback |
| **Auth & Docs** | Argon2 (`argon2-cffi`), PyJWT (`HS256`), ReportLab, Pillow, pypdf |

---

## Built-In Test Scenarios (Happy Path + 4 Edge Cases)

When `ENABLE_DEMO_TOOLS=true` (local/sandbox mode), `/submit` exposes the collapsible **Sandbox / Sample Test Packets** selector backed by real generated PDFs and PNGs in [`backend/fixtures/generated/`](./backend/fixtures/generated):

| Scenario | Jurisdiction | Triggered Rules & Behavior | Outcome |
| :--- | :---: | :--- | :---: |
| **1. Meridian Precision Components Pvt. Ltd.** | `IN` | Valid Mod-36 GSTIN, corporate `K` PAN, HDFC IFSC, fresh bank letter, active ISO cert; AI Tier 1 normalization (`Pvt. Ltd.` ↔ `PRIVATE LIMITED`). | **`Approved`** |
| **2. BrightScale Logistics → BrightScale Freight Systems LLC** | `US` | v1 attaches commercial invoice in bank slot + expired COI + unverified DBA trade name. Mints magic link; v2 uploads fresh Chase letter + renewed COI + Texas DBA cert. | **`Pending` → `Approved`** |
| **3. Summit Advisory LLC** | `US` | Valid W-9/COI, but bank letter lists personal holder (`Carter Personal Holdings`) and account `88401928374` collides with seeded `BlueRidge Consulting Inc.`. Triggers anti-tipping-off external email + internal `CRITICAL` fraud alert. | **`Rejected`** (locked) |
| **4. Kestrel Tech Solutions Pvt. Ltd.** | `IN` | Corporate Indian entity submits personal `P` PAN (`29AAAPK...`) paired with a German IBAN in bank docs (`JURISDICTION_CONFLICT` + `CROSS_DOC_IDENTITY_CONFLICT`). | **`Rejected`** (locked) |
| **5. Northstar Cloud Systems Inc.** | `US` | Rotated/blurred PNG bank letter (extracted cleanly above `0.65` legibility), unsigned W-9 (`STALE_OR_EXPIRED_DOCUMENT`), and 1-digit ABA routing typo (`021000022`). | **`Pending`** |

---

## API Overview

| Domain | Endpoints |
| :--- | :--- |
| **Auth & Session** | `POST /api/auth/signup`, `POST /api/auth/login`, `POST /api/auth/demo-login`, `POST /api/auth/refresh`, `POST /api/auth/logout`, `GET /api/auth/me` |
| **Public Vendor Portal** | `POST /api/portal/submissions`, `GET /api/portal/runs/{run_id}/stream`, `GET /api/portal/runs/{run_id}/status`, `GET /api/portal/resubmit/{token}`, `POST /api/portal/resubmit/{token}` |
| **Ops Cases & Live SSE** | `GET /api/cases`, `POST /api/cases`, `GET /api/cases/{case_id}`, `POST /api/cases/{case_id}/resubmit`, `GET /api/runs/{run_id}/stream`, `GET /api/cases/{case_id}/documents/{doc_id}` |
| **HITL, PII & Comms** | `POST /api/cases/{case_id}/review`, `POST /api/cases/{case_id}/reveal-pii`, `POST /api/cases/{case_id}/emails/resend`, `GET /api/cases/{case_id}/export` |
| **Registry, Webhooks & Cron** | `GET /api/registry`, `GET /api/registry/export.csv`, `GET/POST/DELETE /api/webhooks`, `POST /api/webhooks/{id}/test`, `POST /api/cron/send-reminders`, `POST /api/demo/reset`, `GET /api/health` |

---

## Repository Structure

```text
├── backend/
│   ├── alembic/                  # Alembic migrations (0001_initial_schema: 12 tables)
│   ├── app/
│   │   ├── ai/                   # GeminiAIProvider + model fallback chain & structured prompts
│   │   ├── api/                  # routes.py, portal_routes.py, review_routes.py, integration_routes.py, demo_presets.py
│   │   ├── auth/                 # Argon2 hashing, JWT/magic tokens, RBAC dependencies
│   │   ├── services/             # 6-stage pipeline, doc_preprocessor, email_service, webhook_service, SSE event_bus
│   │   ├── utils/                # PII masking helpers
│   │   └── validators/           # Pure-Python Gates G1-G6, tax IDs, banking checksums, freshness, name normalizer
│   ├── fixtures/                 # Repeatably generated synthetic PDFs & scanned PNGs
│   ├── tests/                    # 32 pytest tests with PRAGMA foreign_keys=ON & mocked AI/SMTP/HTTP
│   ├── Dockerfile
│   └── pyproject.toml
├── frontend/
│   ├── src/app/                  # /, /submit, /cases/[caseId], /registry, /policy, /settings, /login, /signup, /portal/*
│   ├── src/components/           # AppShell, AuthContext, PipelineStepper, ExtractionInspector, CommsSplitView, PortalTracker
│   └── src/lib/                  # Typed API client, auth token handling, shared types & constants
├── docs/
│   ├── 01-process-map.md
│   ├── 02-policy-and-assumptions.md
│   └── 03-tech-stack.md
├── DEPLOYMENT_SETUP.md           # Full production setup guide (Neon/Supabase, R2/S3, Resend DNS, Render, Vercel, Cron)
├── docker-compose.yml
└── render.yaml
```

---

## Running Locally

### Option A: Native `uv` + `npm`

**1. Backend (FastAPI on `:8000`):**
```powershell
cd backend
copy .env.example .env   # Add your GEMINI_API_KEY
uv sync
uv run pytest -v         # Runs all 32 deterministic & SaaS feature tests (zero live Gemini quota used)
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```
Default local admin (auto-seeded on first startup if `users` is empty): `admin@vendorgate.local` / `AdminDemo123!` (configurable via `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD`).

**2. Frontend (Next.js on `:3000`):**
```powershell
cd frontend
copy .env.example .env.local
npm install
npm run dev
```
* **Internal Ops Console:** `http://localhost:3000`
* **External Vendor Portal:** `http://localhost:3000/portal/apply`

### Option B: Docker Compose
```powershell
copy backend\.env.example backend\.env   # Add your GEMINI_API_KEY
docker compose up --build
```

---

## Further Documentation
* [`DEPLOYMENT_SETUP.md`](./DEPLOYMENT_SETUP.md) — Step-by-step cloud go-live checklist (PostgreSQL, Google AI billing, Cloudflare R2, Resend DNS verification, Render, Vercel, UptimeRobot/Cron)
* [`docs/01-process-map.md`](./docs/01-process-map.md) — Detailed stage process map & state transitions
* [`docs/02-policy-and-assumptions.md`](./docs/02-policy-and-assumptions.md) — Operational rules, tax/bank algorithms, freshness bounds, decision thresholds
* [`docs/03-tech-stack.md`](./docs/03-tech-stack.md) — Stack rationale, database entity design, and SSE streaming architecture
