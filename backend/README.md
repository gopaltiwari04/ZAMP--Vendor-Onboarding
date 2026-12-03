# Vendor Onboarding Backend (PS-2)

FastAPI + Python 3.12 (`uv`) backend implementing the 6-stage automated vendor onboarding pipeline:

1. **Stage 1 (`intake`)**: Form validation, MIME/magic-byte verification, SHA-256 hashing, `Submitted -> Validating` transition.
2. **Stage 2 (`extraction`)**: Gemini multimodal classification & structured field extraction (`google-genai` `gemini-2.5-flash`).
3. **Stage 3 (`deterministic_gates`)**: Pure-Python Gates `G1–G6` (`IN` GSTIN Mod-36 + PAN entity check, `US` EIN + ABA Mod-10, `EU` IBAN Mod-97-10 + VAT, 180d/365d freshness, sanctions watchlist, duplicate bank account, cross-field consistency).
4. **Stage 4 (`ai_reasoning`)**: Semantic entity name equivalence (Tiers 1–4) & cross-document forensic consistency.
5. **Stage 5 (`decision`)**: Deterministic Precedence Engine (`REJECTED > PENDING > APPROVED`) + Vendor Master activation.
6. **Stage 6 (`outbound_comms`)**: Tailored vendor email + anti-tipping-off internal fraud escalation alerts.

## Quickstart

```powershell
cd backend
copy .env.example .env   # Add your GEMINI_API_KEY
uv sync
uv run python -m fixtures.generate_fixtures
uv run pytest
uv run uvicorn app.main:app --reload --port 8000
```

## API Endpoints

- `GET /api/health`
- `POST /api/cases` (multipart `form_json` + `tax_doc`, `bank_doc`, `compliance_doc`, optional `dba_doc`)
- `GET /api/runs/{run_id}/stream` (replay-safe SSE stream)
- `GET /api/cases`
- `GET /api/cases/{case_id}`
- `POST /api/cases/{case_id}/resubmit`
- `GET /api/cases/{case_id}/documents/{doc_id}`
- `GET /api/registry`
