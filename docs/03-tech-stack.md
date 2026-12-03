# PS-2: Vendor Onboarding — Locked Tech Stack & Architecture

**Independent-Tools Attestation:** This architecture uses **zero Zamp or Pace tools, APIs, or SDKs**. Every component runs on independent, open-source, or standard developer infrastructure and executes live end-to-end.

---

## 1. Locked Technology Stack

| Layer | Choice | Exact Rationale (5-Day Reliability + Demo Quality) |
| :--- | :--- | :--- |
| **Frontend UI** | **Next.js (App Router, TypeScript) + Tailwind CSS + Lucide Icons** | Ships a responsive, clean Procurement Ops UI quickly: (1) Live Run Execution View with real-time stage streaming, (2) History & Status Dashboard, (3) Side-by-Side Form vs. Extracted Document Inspector, (4) Interactive Submission & 1-Click Scenario Runner + Resubmission Loop. Deploys reliably on **Vercel** or runs locally (`localhost:3000`). |
| **Backend & Rule Engine** | **FastAPI (Python 3.12, managed with `uv`) + Pydantic v2** | Strict Pydantic models enforce Gemini JSON schemas, deterministic tax/bank checksums (Mod-36, ABA Mod-10, IBAN Mod-97-10), and clean state machine transitions. Native **Server-Sent Events (`SSE`)** stream stage-by-stage progress live to the frontend. |
| **AI Extraction & Reasoning** | **Google Gemini API (`google-genai` SDK)** — `gemini-2.5-flash` (default) | Native multimodal ingestion for both machine-readable PDFs and scanned PNG/JPG documents in a single unified call; fast latency ideal for live interview demos; strict structured JSON output (`response_schema`); configurable model ID via env var (`GEMINI_MODEL`). |
| **Database & File Storage** | **PostgreSQL (Supabase Postgres + Storage)** with **SQLAlchemy 2.0 + local SQLite/disk fallback** | Production deployment targets **Supabase Postgres** + file storage. A `DATABASE_URL` fallback to local SQLite + local disk storage ensures the live interview demo **cannot fail** even under restrictive network/firewall conditions. |
| **Testing & Demo Fixtures** | **`pytest` + `reportlab` / `Pillow` (synthetic realistic PDF & scanned-image fixtures)** | Deterministic unit/integration tests verify every checksum, freshness gate, decision precedence rule, and state transition. Scripted PDF generators produce realistic vendor packets (including scanned/rotated docs) on demand. |
| **Deployment Topology** | **Vercel (Frontend) + Render / Railway (FastAPI Backend) + Supabase (Postgres)** | Clean separation of concerns, public HTTPS URL for async submission review, and identical local `docker-compose` / `uv` + `npm` workflow for live backup. |

*(Local runtime baseline verified: Python 3.12.1, `uv` 0.12.15, Node v22.14.0, npm 10.9.2, Git 2.49.0.)*

---

## 2. Core Data Model (Preview)

Six relational tables keep every onboarding run completely auditable and versioned:

1. **`onboarding_cases`**: `case_id`, `status` (`Submitted` | `Validating` | `Approved` | `Pending` | `Rejected` | `Resubmitted`), `current_version`, `resubmission_count`, `declared_jurisdiction`, `legal_name`, `created_at`, `updated_at`.
2. **`submission_versions`**: `version_id`, `case_id`, `version_number`, `form_payload_json`, `diff_from_previous_json`, `submitted_at`.
3. **`uploaded_documents`**: `doc_id`, `version_id`, `slot_name`, `filename`, `mime_type`, `sha256_hash`, `storage_path`, `classified_type`, `legibility_score`, `extracted_json`, `visual_anomaly_flags_json`.
4. **`validation_runs`**: `run_id`, `case_id`, `version_id`, `started_at`, `completed_at`, `final_decision`, `deterministic_findings_json`, `ai_reasoning_json`, `ai_summary`, `outbound_vendor_email_json`, `internal_alert_json`.
5. **`audit_events`**: Append-only immutable log (`event_id`, `case_id`, `run_id`, `timestamp`, `stage`, `from_state`, `to_state`, `actor`, `details_json`).
6. **`vendor_master_registry` & `sanctions_watchlist`**: Seeded realistic existing vendors (for `DUPLICATE_BANK_ACCOUNT` & `DUPLICATE_ACTIVE_VENDOR` detection) and watchlist entries (for `SANCTIONS_WATCHLIST_HIT`), updated automatically whenever a run reaches `Approved`.

---

## 3. Real-Time Live Run Streaming Architecture

Deliverable 1 explicitly evaluates *"a live run view (showing each stage as it executes) and a dashboard (showing history, status, and outputs across runs)."*

- **Execution Flow**:
  1. `POST /api/cases` creates the `Submitted` record + `v1` documents and returns `{ case_id, run_id }`.
  2. Frontend connects immediately to `GET /api/runs/{run_id}/stream` (Server-Sent Events).
  3. Backend runs the 6-stage pipeline asynchronously, emitting typed SSE events (`stage_started`, `doc_extracted`, `gate_evaluated`, `ai_reasoning_completed`, `decision_made`, `comms_drafted`, `run_completed`) while persisting every event to `audit_events`.
  4. If the user refreshes mid-run or revisits a historical run, `GET /api/cases/{case_id}` hydrates the exact persisted timeline, extracted side-by-side table, rule gates, AI reasoning, and outbound email preview.

---

## 4. 5-Day Execution Roadmap

| Day | Focus | Exit Criteria |
| :--- | :--- | :--- |
| **Day 1 (Current)** | Process Map, Explicit Policy & Stack Lock | Docs finalized & stack approved; zero premature code. |
| **Day 2** | Backend Foundation & Happy Path End-to-End | DB schema, deterministic rule engine (`IN`/`US`/`EU` tax & bank checksums, freshness), Gemini extraction + reasoning, SSE run stream, and **Happy Path** passing end-to-end. |
| **Day 3** | Frontend Ops Console & Live Run View | Next.js dashboard (runs list + KPIs), intake form + real file upload, Live Run Stage Tracker, Side-by-Side Extraction Inspector, and Outbound Email Viewer. |
| **Day 4** | Edge Cases, Resubmission Loop & PDF Fixtures | Realistic PDF + scanned-image fixture generator, 1-click Demo Preset selector (Happy Path + 4 Edge Cases), full `Pending -> Resubmitted -> Validating -> Approved` flow, `pytest` suite covering all policy rules. |
| **Day 5** | Deployment, Polish, Rehearsal & Demo Video | Deploy to Vercel + Render/Railway + Supabase, verify live cloud + local execution, record 5-minute Loom walkthrough (happy path + edge cases), rehearse live pitch Q&A. |
