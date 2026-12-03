# VendorGate Ops — B2B Vendor Onboarding & Compliance SaaS

> **Built With Zero Zamp or Pace Tools:** 100% independent open cloud stack — **Next.js (App Router) + FastAPI + PostgreSQL (Neon/Supabase) + Cloudflare R2/S3 + Resend + Google Gemini API**.  
> **Production Deployment Checklist:** See [`DEPLOYMENT_SETUP.md`](./DEPLOYMENT_SETUP.md) for step-by-step cloud setup (Neon/Supabase, R2/S3, Resend DNS, Render/Railway, Vercel, and cron monitors).

---

## Platform Capabilities & Architecture

**VendorGate** is a dual-portal, production-hardened B2B Vendor Onboarding & Compliance platform operating over a 6-stage deterministic + multimodal AI pipeline (`Submitted -> Validating -> Approved | Pending | Rejected`, with `Pending -> Resubmitted -> Validating` capped at 3 attempts):

### Dual-Portal Experience & Security (RBAC)
* **Internal Procurement Ops Console (`/`, `/cases/[caseId]`, `/registry`, `/settings`):** Protected by **Argon2 password hashing** and signed **JWT `HttpOnly` cookies** (+ Bearer header & SSE `?token=` support) across two roles (`ops_admin`, `compliance_reviewer`).
* **Public Vendor Self-Service Portal (`/portal/apply`):** Rate-limited, honeypot-protected supplier onboarding portal requiring zero vendor login, streaming vendor-safe live status (internal watchlist hits, duplicate bank collisions, and fraud rules are never exposed externally).
* **Single-Use Magic Resubmission Links (`/portal/resubmit/[token]`):** Pending vendor emails embed signed, expiring (7-day), single-use correction links preloaded with masked non-flagged fields (`••••8374`) and itemized remediation tasks.
* **PII Masking & Audited Reveal:** Tax IDs and bank account/IBAN numbers are masked by default across ops API responses and UI inspectors; unmasking requires `POST /api/cases/{id}/reveal-pii`, creating an immutable `pii_viewed` audit log entry.

### Real-World Ingestion, HITL & Enterprise Integrations
* **Arbitrary Real-World Document Preprocessor:** Validates PDF, PNG, JPEG, and WebP magic bytes up to 15 MB, auto-orients EXIF camera scans, converts RGBA/CMYK/WebP to RGB, downscales images > 2400 px, caps PDFs to 8 pages, and catches encrypted files early as `PENDING_TRIGGER: PASSWORD_PROTECTED_PDF`. Includes India GST-exempt sole-proprietor PAN-only support.
* **Transactional Email & Delivery Audit:** Primary **Resend HTTPS API** with automatic **SMTP fallback**, `EMAIL_MODE=live|log_only`, staging `EMAIL_OVERRIDE_TO` safety redirect, anti-tipping-off rejection templates, internal compliance alerts, delivery audit history, and one-click **Resend**.
* **Human-in-the-Loop (HITL) Compliance Overrides:** Authorized reviewers can trigger `manual_approve`, `request_clarification`, `confirm_reject`, or `add_note` with mandatory written rationale logged to `audit_events`.
* **Cloud Object Storage & Migrations:** S3-compatible storage (`boto3` for Cloudflare R2 / AWS S3 / Supabase S3) with DB `file_bytes` fallback, plus **Alembic** SQL schema migrations (`backend/alembic/`).
* **ERP Webhooks, Exports & SLA Reminders:** HMAC-SHA256 signed outbound webhooks (`X-Webhook-Signature`), one-click **Audit JSON** and **Vendor Master CSV** exports, startup stale-run recovery, and `POST /api/cron/send-reminders` for 48-hour Pending reminders.

### Deterministic vs. AI Responsibility Split

| Layer | Owned By | Responsibilities |
| :--- | :--- | :--- |
| **Stage 1: Intake & Preprocessing** | Deterministic Python | Magic-byte MIME validation (PDF/PNG/JPEG/WebP), EXIF transpose & >2400px downscaling, encrypted PDF detection, SHA-256 versioning & delta diffing |
| **Stage 2: Document Extraction** | Multimodal Gemini AI | Actual document type triage (`INVOICE_WRONG_DOC`, unsigned docs, visual tampering flags), structured field extraction + verbatim evidence quotes |
| **Stage 3: Policy Gates (`G1–G6`)** | Deterministic Python | `IN` GSTIN Mod-36 + PAN / GST-exempt sole prop, `US` EIN + ABA Mod-10, `EU` VAT + IBAN Mod-97-10 + BIC, freshness limits, duplicate bank & sanctions watchlist checks |
| **Stage 4: Forensic Reasoning** | Gemini AI | 4-tier legal entity name equivalence (`Pvt Ltd` ↔ `Private Limited`, DBA bridge vs. personal account), address coherence, non-temporal contradictions |
| **Stage 5: Precedence Engine** | Deterministic Python | Strict `REJECTED > PENDING > APPROVED` precedence, terminal `Rejected` lock, 3-resubmission limit, Vendor Master activation |
| **Stage 6: Communications & Hooks** | Gemini + Delivery Service | Approved welcome + Vendor ID, Pending magic-link remediation email, **anti-tipping-off** Rejected notice + internal escalation dossier, HMAC webhooks |

---

## Sandbox Evaluation Scenarios (Optional Demo Tools)

When `ENABLE_DEMO_TOOLS=true` and `ENABLE_DEMO_LOGIN=true` (local dev/staging), evaluators can sign in with 1 click on `/login` and expand the collapsible **Sandbox / Sample Test Packets** bar on `/submit` to test all 5 synthetic flows (`Meridian IN Approved`, `BrightScale US Pending -> Resubmit -> Approved`, `Summit US Fraud Rejected`, `Kestrel IN Conflict Rejected`, `Northstar US Scanned PNG Pending`). In production (`ENABLE_DEMO_TOOLS=false`, `ENABLE_DEMO_LOGIN=false`), all demo helpers and reset endpoints are disabled.

---

## Running Locally

### Option A: Native `uv` + `npm`

**1. Start Backend (FastAPI on `:8000`):**
```powershell
cd backend
copy .env.example .env   # Add your GEMINI_API_KEY
uv sync
uv run pytest -v         # Runs full deterministic + SaaS feature tests (zero live Gemini quota used)
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --port 8000
```

Default local seeded admin (auto-seeded on startup when `users` is empty): `admin@vendorgate.local` / `AdminDemo123!` (configurable via `SEED_ADMIN_EMAIL` / `SEED_ADMIN_PASSWORD`).

**2. Start Frontend (Next.js on `:3000`):**
```powershell
cd frontend
copy .env.example .env.local
npm install
npm run dev
```

- Internal Ops Console: `http://localhost:3000`
- Public Vendor Application Portal: `http://localhost:3000/portal/apply`

### Option B: Docker Compose
```powershell
copy backend\.env.example backend\.env   # Add your GEMINI_API_KEY
docker compose up --build
```

---

## Reference Documentation

- [`DEPLOYMENT_SETUP.md`](./DEPLOYMENT_SETUP.md) — Production go-live setup (Neon/Supabase, R2/S3, Resend DNS, Render/Railway, Vercel, Cron)
- [`docs/01-process-map.md`](./docs/01-process-map.md) — End-to-end stages, Mermaid diagrams & canonical state machine
- [`docs/02-policy-and-assumptions.md`](./docs/02-policy-and-assumptions.md) — Jurisdictions, checksums, 4-tier name matching, freshness & precedence policy
- [`docs/03-tech-stack.md`](./docs/03-tech-stack.md) — Independent tech stack, data model & SSE streaming design
