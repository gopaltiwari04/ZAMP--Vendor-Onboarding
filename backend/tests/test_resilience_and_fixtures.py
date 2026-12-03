from datetime import date, timedelta
import json
import os
from pathlib import Path
from types import SimpleNamespace
import time
import pytest

from app.ai.gemini_provider import GeminiAIProvider, clear_model_cooldowns
from app.api import demo_presets
from app.schemas import AIReasoningResult


class _FakeModels:
    def __init__(self, behaviors: dict[str, list]):
        self.behaviors = behaviors
        self.calls: list[str] = []

    def generate_content(self, model: str, contents, config):
        self.calls.append(model)
        queue = self.behaviors.get(model, [])
        outcome = queue.pop(0) if len(queue) > 1 else (queue[0] if queue else None)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(parsed=outcome, text=None)


@pytest.mark.asyncio
async def test_gemini_fallback_on_daily_429_and_sticky_cooldown():
    clear_model_cooldowns()
    sample_reasoning = AIReasoningResult(
        name_match_verdict="EXACT_OR_SUFFIX_EQUIVALENT",
        name_match_confidence=0.98,
        name_match_explanation="Match",
        address_consistent=True,
        address_severity="PASS",
        address_explanation="Consistent",
        forensic_findings=[],
        reasoning_summary="Clean",
    )

    fake_models = _FakeModels(
        {
            "gemini-2.5-flash": [
                RuntimeError(
                    "429 RESOURCE_EXHAUSTED. GenerateRequestsPerDayPerProjectPerModel-FreeTier"
                )
            ],
            "gemini-3.5-flash-lite": [sample_reasoning],
        }
    )

    provider = GeminiAIProvider(
        api_key="test-key",
        model_name="gemini-2.5-flash",
        fallback_models=["gemini-3.5-flash-lite", "gemini-3-flash-preview"],
    )
    provider._client = SimpleNamespace(models=fake_models)  # type: ignore[assignment]

    res1 = await provider._generate_structured(["hi"], "sys", AIReasoningResult)
    assert res1.name_match_verdict == "EXACT_OR_SUFFIX_EQUIVALENT"
    assert provider.last_model_used == "gemini-3.5-flash-lite"
    assert fake_models.calls == ["gemini-2.5-flash", "gemini-3.5-flash-lite"]
    assert provider.fallback_history[0]["from_model"] == "gemini-2.5-flash"
    assert provider.fallback_history[0]["to_model"] == "gemini-3.5-flash-lite"

    # Second call should skip cooled-down primary model immediately
    res2 = await provider._generate_structured(["hi2"], "sys", AIReasoningResult)
    assert res2.name_match_verdict == "EXACT_OR_SUFFIX_EQUIVALENT"
    assert fake_models.calls == [
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.5-flash-lite",
    ]
    clear_model_cooldowns()


@pytest.mark.asyncio
async def test_gemini_does_not_fallback_on_invalid_argument():
    clear_model_cooldowns()
    fake_models = _FakeModels(
        {
            "gemini-2.5-flash": [RuntimeError("400 INVALID_ARGUMENT: bad schema")],
            "gemini-3.5-flash-lite": [RuntimeError("should not be reached")],
        }
    )
    provider = GeminiAIProvider(
        api_key="test-key",
        model_name="gemini-2.5-flash",
        fallback_models=["gemini-3.5-flash-lite"],
    )
    provider._client = SimpleNamespace(models=fake_models)  # type: ignore[assignment]

    with pytest.raises(RuntimeError, match="INVALID_ARGUMENT"):
        await provider._generate_structured(["hi"], "sys", AIReasoningResult)
    assert fake_models.calls == ["gemini-2.5-flash"]
    clear_model_cooldowns()


def test_ensure_generated_fixtures_regenerates_when_missing_old_or_stale_date(
    tmp_path: Path, monkeypatch
):
    target_root = tmp_path / "generated"
    monkeypatch.setattr(demo_presets, "GENERATED_ROOT", target_root)

    regen_calls = 0

    def fake_generate():
        nonlocal regen_calls
        regen_calls += 1
        target_root.mkdir(parents=True, exist_ok=True)
        manifest = {"generated_at": date.today().isoformat(), "scenarios": []}
        (target_root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        return manifest

    monkeypatch.setattr(demo_presets, "generate_all_fixtures", fake_generate)

    # 1. Missing manifest -> generates
    m1 = demo_presets.ensure_generated_fixtures(max_age_hours=24)
    assert regen_calls == 1
    assert m1["generated_at"] == date.today().isoformat()

    # 2. Fresh manifest -> reuses without regenerating
    demo_presets.ensure_generated_fixtures(max_age_hours=24)
    assert regen_calls == 1

    # 3. Manifest older than 24 hours -> regenerates
    old_ts = time.time() - (25 * 3600)
    os.utime(target_root / "manifest.json", (old_ts, old_ts))
    demo_presets.ensure_generated_fixtures(max_age_hours=24)
    assert regen_calls == 2

    # 4. Manifest from yesterday's date (even if mtime < 24h) -> regenerates
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    (target_root / "manifest.json").write_text(
        json.dumps({"generated_at": yesterday, "scenarios": []}), encoding="utf-8"
    )
    demo_presets.ensure_generated_fixtures(max_age_hours=24)
    assert regen_calls == 3


def test_postgres_url_normalization_ssl_and_cors_trim():
    from app.config import Settings

    s_supa = Settings(
        DATABASE_URL="postgres://user:pass@db.proj.supabase.co:6543/postgres?pgbouncer=true",
        CORS_ORIGINS="https://vendorgate.vercel.app/, http://localhost:3000/ ",
    )
    resolved = s_supa.resolved_database_url
    assert resolved.startswith("postgresql+psycopg://user:pass@db.proj.supabase.co:6543/postgres")
    assert "pgbouncer" not in resolved
    assert "sslmode=require" in resolved
    assert s_supa.cors_origin_list == [
        "https://vendorgate.vercel.app",
        "http://localhost:3000",
    ]

    s_local = Settings(DATABASE_URL="postgresql://postgres:postgres@localhost:5432/app")
    assert s_local.resolved_database_url == "postgresql+psycopg://postgres:postgres@localhost:5432/app"


@pytest.mark.asyncio
async def test_health_fields_db_byte_fallback_and_pipeline_failure_state(test_app, admin_headers):
    from httpx import ASGITransport, AsyncClient
    from fixtures.generate_fixtures import GENERATED_ROOT, generate_all_fixtures
    from tests.conftest import FixtureAwareFakeAIProvider

    generate_all_fixtures()
    folder = GENERATED_ROOT / "01_happy_path_meridian_in"
    form_json = (folder / "form.json").read_text(encoding="utf-8")

    # 1. Verify lightweight /api/health metadata
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        h = (await client.get("/api/health")).json()
        assert h["status"] == "ok"
        assert "primary_model" in h
        assert "fallback_models" in h
        assert h["fixtures_ready"] is True

        # 2. Simulate upstream extraction failure -> clean run_failed with stage='extraction'
        class FailingProvider(FixtureAwareFakeAIProvider):
            async def extract_document(self, *args, **kwargs):
                raise RuntimeError("Upstream 429 test error")

        test_app.state.ai_provider = FailingProvider()
        with open(folder / "tax_doc_gst_cert.pdf", "rb") as f_tax:
            created = await client.post(
                "/api/cases",
                data={"form_json": form_json},
                files={"tax_doc": ("tax_doc_gst_cert.pdf", f_tax, "application/pdf")},
            )
        assert created.status_code == 201
        data = created.json()

        # Drain SSE stream
        events = []
        async with client.stream("GET", data["stream_url"]) as resp:
            buf = []
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    buf.append(line[6:])
                elif line == "" and buf:
                    events.append(json.loads("\n".join(buf)))
                    buf = []
        assert events[-1]["event_type"] == "run_failed"
        assert events[-1]["stage"] == "extraction"

        detail = (await client.get(f"/api/cases/{data['case_id']}")).json()
        assert detail["runs"][0]["status"] == "failed"
        assert "Upstream 429 test error" in detail["runs"][0]["error_message"]

        # 3. Simulate Render ephemeral disk wipe: delete disk file and verify DB file_bytes fallback serves PDF
        doc = detail["versions"][0]["documents"][0]
        db_factory = test_app.state.db_factory
        db = db_factory()
        try:
            from app.models import UploadedDocument

            row = db.get(UploadedDocument, doc["doc_id"])
            assert row is not None and row.file_bytes is not None
            Path(row.storage_path).unlink(missing_ok=True)
        finally:
            db.close()

        dl = await client.get(f"/api/cases/{data['case_id']}/documents/{doc['doc_id']}")
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF")
