# VendorGate SaaS — Production Cloud Deployment Guide

> **Zero Zamp/Pace Dependencies:** This platform runs exclusively on independent cloud infrastructure (**Vercel + Render/Railway + Neon/Supabase PostgreSQL + Cloudflare R2/S3 + Resend + Google Gemini API**).

Complete the external service setup steps below **in order** before going live. All secret keys must be generated freshly for production and entered directly into your host dashboards (never committed to Git).

---

## 1. Provision Production PostgreSQL (Neon or Supabase)

1. Create a new project in **Neon** (`neon.tech`) or **Supabase** (`supabase.com`).
2. Copy the PostgreSQL connection string (`postgresql://...` or `postgres://...`).
   - `backend/app/config.py` automatically normalizes `postgres://` / `postgresql://` → `postgresql+psycopg://`, strips unsupported `pgbouncer` parameters, and appends `sslmode=require` for non-localhost hosts.
3. Database schema migrations are managed by **Alembic** (`backend/alembic/versions/0001_initial_schema.py`).
   - `backend/Dockerfile` automatically runs `/app/.venv/bin/alembic upgrade head` before starting `uvicorn`, so all 12 relational tables are migrated automatically on deploy.

---

## 2. Configure Google Gemini API Key & Billing

1. Go to [Google AI Studio](https://aistudio.google.com/) and create a project API key.
2. **Attach Cloud Billing (Pay-As-You-Go)** to the project so production onboarding packets are not capped by the free-tier 20 RPD quota.
3. Keep the default fallback chain configured in `backend`:
   - `GEMINI_MODEL=gemini-2.5-flash`
   - `GEMINI_FALLBACK_MODELS=gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite`

---

## 3. Provision Cloudflare R2 (or AWS S3 / Supabase S3) Object Storage

1. Create a **private bucket** (e.g., `vendorgate-documents`) in **Cloudflare R2** (or AWS S3).
   - Keep public bucket access **disabled**. Uploaded vendor PDFs/images are served strictly through authenticated backend `/api/cases/{case_id}/documents/{doc_id}` checks.
2. Create an S3 API Token with **Object Read & Write** permissions scoped to that bucket and record:
   - `S3_ENDPOINT_URL` — e.g., `https://<cloudflare-account-id>.r2.cloudflarestorage.com`
   - `S3_BUCKET_NAME` — e.g., `vendorgate-documents`
   - `S3_ACCESS_KEY_ID`
   - `S3_SECRET_ACCESS_KEY`
   - `S3_REGION=auto` *(use `us-east-1` etc. if deploying on AWS S3 instead of R2)*

*(If left blank, storage falls back to local disk + PostgreSQL `file_bytes` column — suitable for local dev only; S3/R2 is strongly recommended for production.)*

---

## 4. Configure Transactional Email (Resend + Optional SMTP Fallback)

1. Sign in to [Resend](https://resend.com/) and add your sending domain (e.g., `mail.yourdomain.com`).
2. Add the DNS records provided by Resend (**SPF TXT, DKIM TXT, and DMARC**) at your DNS registrar and wait for status **Verified**.
   - While using Resend's sandbox sender (`onboarding@resend.dev`), Resend only delivers to your own account email. Verifying a custom domain is mandatory to email external vendors.
3. Create a Resend API key and configure:
   - `EMAIL_MODE=live`
   - `RESEND_API_KEY=re_...`
   - `EMAIL_FROM=VendorGate Ops <onboarding@mail.yourdomain.com>`
   - `COMPLIANCE_ALERT_EMAIL=risk-ops@yourdomain.com`
   - *(Staging safety option)* Set `EMAIL_OVERRIDE_TO=qa@yourdomain.com` in staging so real vendor test emails redirect safely to your QA inbox with a `[STAGING]` banner. Leave **blank** in production.
   - *(Optional SMTP resilience)* Populate `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` for automatic fallback if the Resend API fails.

---

## 5. Generate Cryptographic Production Secrets

Generate **4 unique 32-byte hex secrets** cleanly using Python or OpenSSL:

```powershell
# PowerShell (Python 3.12+)
1..4 | ForEach-Object { python -c "import secrets; print(secrets.token_hex(32))" }
```

```bash
# macOS / Linux
for i in 1 2 3 4; do openssl rand -hex 32; done
```

Assign each distinct output to:
1. `JWT_SECRET_KEY`
2. `RESUBMIT_TOKEN_SECRET`
3. `WEBHOOK_SIGNING_SECRET`
4. `CRON_SECRET`

---

## 6. Deploy Backend (`backend/`) to Render or Railway

Deploy using [`render.yaml`](./render.yaml) (Blueprint) or configure a Docker Web Service pointing to Root Directory `backend` (`Dockerfile`).

Set these environment variables on your backend host:

| Variable | Recommended Production Value |
| :--- | :--- |
| `ENVIRONMENT` | `production` |
| `FRONTEND_BASE_URL` | `https://<your-vercel-domain>.vercel.app` |
| `CORS_ORIGINS` | `https://<your-vercel-domain>.vercel.app` |
| `DATABASE_URL` | Neon / Supabase Postgres connection string |
| `GEMINI_API_KEY` | AI Studio API key (`AIza...`) |
| `GEMINI_MODEL` | `gemini-2.5-flash` |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash-lite,gemini-3-flash-preview,gemini-3.1-flash-lite` |
| `JWT_SECRET_KEY` | Generated 64-char hex secret #1 |
| `RESUBMIT_TOKEN_SECRET` | Generated 64-char hex secret #2 |
| `WEBHOOK_SIGNING_SECRET` | Generated 64-char hex secret #3 |
| `CRON_SECRET` | Generated 64-char hex secret #4 |
| `SEED_ADMIN_EMAIL` | Your corporate admin email (`ops-admin@yourdomain.com`) |
| `SEED_ADMIN_PASSWORD` | Strong unique password (min 12 chars) |
| `ENABLE_DEMO_LOGIN` | `false` *(locks down 1-click demo login in production)* |
| `ENABLE_DEMO_TOOLS` | `false` *(hides demo presets bar and `/api/demo/reset`)* |
| `EMAIL_MODE` | `live` |
| `RESEND_API_KEY` | `re_...` |
| `EMAIL_FROM` | `VendorGate Ops <onboarding@mail.yourdomain.com>` |
| `EMAIL_OVERRIDE_TO` | *(leave blank in production)* |
| `COMPLIANCE_ALERT_EMAIL` | Internal risk escalation inbox |
| `S3_ENDPOINT_URL` | Cloudflare R2 / S3 endpoint URL |
| `S3_BUCKET_NAME` | Private bucket name |
| `S3_ACCESS_KEY_ID` | R2 / S3 access key |
| `S3_SECRET_ACCESS_KEY` | R2 / S3 secret key |
| `S3_REGION` | `auto` |
| `STALE_RUN_TIMEOUT_SECONDS` | `300` |
| `SLA_REMINDER_HOURS` | `48` |

> **Important Security Note:** If `ENABLE_DEMO_LOGIN=true` is enabled for evaluator sandboxing, set it back to `false` before onboarding real vendor traffic.

---

## 7. Deploy Frontend (`frontend/`) to Vercel

1. Import the repository into **Vercel** and set **Root Directory** to `frontend`.
2. Add environment variable:
   - `NEXT_PUBLIC_API_BASE_URL=https://<your-render-service>.onrender.com` *(no trailing slash)*
3. Deploy Vercel, copy your live production URL (`https://your-app.vercel.app`), then verify `FRONTEND_BASE_URL` and `CORS_ORIGINS` on Render/Railway match that exact origin (including any custom domain).

---

## 8. Configure Uptime Monitor & 48-Hour Pending SLA Cron

In **UptimeRobot** or **cron-job.org**:

1. **Cold-Start / Health Monitor (Every 10 minutes):**
   - Method: `GET`
   - URL: `https://<your-backend>.onrender.com/api/health`
   - Expected HTTP Status: `200`
2. **48-Hour Pending Resubmission Reminder Job (Every 1 hour):**
   - Method: `POST`
   - URL: `https://<your-backend>.onrender.com/api/cron/send-reminders`
   - Header: `X-Cron-Secret: <your-CRON_SECRET>`

---

## 9. Post-Deploy Production Smoke Verification

1. **Verify Health Endpoint:** Open `https://<your-backend>.onrender.com/api/health` and confirm:
   - `"database_backend": "postgres"`
   - `"storage_backend": "s3"`
   - `"email_mode": "live"`
   - `"demo_login_enabled": false`
   - `"demo_tools_enabled": false`
2. **Admin Sign-In & Webhook Test:**
   - Visit `https://<your-frontend>.vercel.app/login` and sign in using `SEED_ADMIN_EMAIL` + `SEED_ADMIN_PASSWORD`.
   - Open **Settings & Webhooks**, add a test webhook receiver URL, and click **Send Test Event** to verify `X-Webhook-Signature` HMAC delivery.
3. **End-to-End External Vendor Portal Flow:**
   - Copy the **Vendor Intake Link** (`/portal/apply`) from the sidebar and open it in an incognito browser window (unauthenticated).
   - Submit an application and watch live portal progress.
   - Verify the **Vendor Email** arrived from your custom Resend domain (`EMAIL_FROM`), and check the Ops Console case detail view:
     - Tax/Bank PII is masked by default (`••••`) until clicking **Reveal Full PII (Audited)**.
     - **Audit Timeline & Diff** logs the `pii_viewed` event cleanly.
     - Test **Compliance Review & Manual Override** (`Add Internal Note` or `Manual Approve`) and click **Export Audit JSON**.
