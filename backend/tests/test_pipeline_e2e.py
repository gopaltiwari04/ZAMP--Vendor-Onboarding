import json
from pathlib import Path
import pytest
from httpx import ASGITransport, AsyncClient

from fixtures.generate_fixtures import GENERATED_ROOT, generate_all_fixtures


async def _collect_sse_events(client: AsyncClient, stream_url: str) -> list[dict]:
    events: list[dict] = []
    async with client.stream("GET", stream_url) as resp:
        assert resp.status_code == 200
        current_data = []
        async for line in resp.aiter_lines():
            if line.startswith("data: "):
                current_data.append(line[6:])
            elif line == "" and current_data:
                events.append(json.loads("\n".join(current_data)))
                current_data = []
    return events


async def _submit_packet(client: AsyncClient, folder: Path, files_map: dict[str, Path]) -> dict:
    form_json = (folder / "form.json").read_text(encoding="utf-8")
    opened = []
    try:
        files = {}
        for slot, fpath in files_map.items():
            f = open(fpath, "rb")
            opened.append(f)
            mime = "image/png" if fpath.suffix.lower() == ".png" else "application/pdf"
            files[slot] = (fpath.name, f, mime)
        resp = await client.post("/api/cases", data={"form_json": form_json}, files=files)
        assert resp.status_code == 201, resp.text
        return resp.json()
    finally:
        for f in opened:
            f.close()


@pytest.mark.asyncio
async def test_happy_path_meridian_e2e_with_sse(test_app, admin_headers):
    generate_all_fixtures()
    folder = GENERATED_ROOT / "01_happy_path_meridian_in"

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            folder,
            {
                "tax_doc": folder / "tax_doc_gst_cert.pdf",
                "bank_doc": folder / "bank_doc_bank_letter.pdf",
                "compliance_doc": folder / "compliance_doc_iso_cert.pdf",
            },
        )
        events = await _collect_sse_events(client, created["stream_url"])
        event_types = [e["event_type"] for e in events]
        assert "state_changed" in event_types
        assert event_types.count("doc_extracted") == 3
        assert "ai_reasoning_completed" in event_types
        assert "decision_made" in event_types
        assert "comms_drafted" in event_types
        assert event_types[-1] == "run_completed"

        # Replay SSE after completion must immediately emit persisted events & exit cleanly
        replayed = await _collect_sse_events(client, created["stream_url"])
        assert [e["event_id"] for e in replayed] == [e["event_id"] for e in events]

        # Inspect final persisted case state
        case_resp = await client.get(f"/api/cases/{created['case_id']}")
        assert case_resp.status_code == 200
        detail = case_resp.json()
        assert detail["status"] == "Approved"
        assert detail["vendor_code"].startswith("VND-")
        assert detail["runs"][0]["final_decision"] == "Approved"
        assert "Welcome!" in detail["runs"][0]["outbound_vendor_email_json"]["subject"]

        # Verify vendor added to VendorMasterRegistry
        reg = (await client.get("/api/registry")).json()
        assert any(v["vendor_code"] == detail["vendor_code"] for v in reg["vendor_master_registry"])


@pytest.mark.asyncio
async def test_edge1_brightscale_pending_then_resubmitted_to_approved(test_app, admin_headers):
    generate_all_fixtures()
    p_init = GENERATED_ROOT / "02_edge1_brightscale_pending_us"
    p_fix = GENERATED_ROOT / "02b_edge1_brightscale_resubmit_us"

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            p_init,
            {
                "tax_doc": p_init / "tax_doc_w9.pdf",
                "bank_doc": p_init / "bank_doc_wrong_invoice.pdf",
                "compliance_doc": p_init / "compliance_doc_expired_coi.pdf",
            },
        )
        await _collect_sse_events(client, created["stream_url"])
        case_v1 = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert case_v1["status"] == "Pending"
        codes_v1 = {f["code"] for f in case_v1["runs"][0]["deterministic_findings_json"] if f["severity"] == "PENDING_TRIGGER"}
        assert {"WRONG_DOCUMENT_ATTACHED", "STALE_OR_EXPIRED_DOCUMENT", "UNVERIFIED_TRADE_NAME"}.issubset(codes_v1)

        # Resubmit with fixed legal name, bank letter, renewed COI, and DBA cert
        form_fix = (p_fix / "form.json").read_text(encoding="utf-8")
        with (
            open(p_fix / "bank_doc_bank_letter.pdf", "rb") as f_bank,
            open(p_fix / "compliance_doc_renewed_coi.pdf", "rb") as f_comp,
            open(p_fix / "dba_doc_registration.pdf", "rb") as f_dba,
        ):
            resub_resp = await client.post(
                f"/api/cases/{created['case_id']}/resubmit",
                data={"form_json": form_fix},
                files={
                    "bank_doc": ("bank_doc_bank_letter.pdf", f_bank, "application/pdf"),
                    "compliance_doc": ("compliance_doc_renewed_coi.pdf", f_comp, "application/pdf"),
                    "dba_doc": ("dba_doc_registration.pdf", f_dba, "application/pdf"),
                },
            )
            assert resub_resp.status_code == 201, resub_resp.text
            resub_data = resub_resp.json()
            assert resub_data["version_number"] == 2
            assert resub_data["status"] == "Resubmitted"

        await _collect_sse_events(client, resub_data["stream_url"])
        case_v2 = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert case_v2["status"] == "Approved"
        assert case_v2["current_version"] == 2
        assert case_v2["resubmission_count"] == 1
        assert case_v2["versions"][1]["diff_from_previous_json"]["field_changes"]["legal_name"]["to"] == "BrightScale Freight Systems LLC"


@pytest.mark.asyncio
async def test_edge2_summit_fraud_rejected_and_locked(test_app, admin_headers):
    generate_all_fixtures()
    folder = GENERATED_ROOT / "03_edge2_summit_fraud_us"

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            folder,
            {
                "tax_doc": folder / "tax_doc_w9.pdf",
                "bank_doc": folder / "bank_doc_bank_letter.pdf",
                "compliance_doc": folder / "compliance_doc_coi.pdf",
            },
        )
        await _collect_sse_events(client, created["stream_url"])
        detail = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert detail["status"] == "Rejected"
        reject_codes = {f["code"] for f in detail["runs"][0]["deterministic_findings_json"] if f["severity"] == "REJECT_TRIGGER"}
        assert "DUPLICATE_BANK_ACCOUNT" in reject_codes
        assert "NAME_MISMATCH_CORPORATE_PERSONAL" in reject_codes
        assert detail["runs"][0]["internal_alert_json"]["severity"] == "CRITICAL"

        # Verify Rejected terminal lock prevents self-resubmission (409 Conflict)
        resub_attempt = await client.post(f"/api/cases/{created['case_id']}/resubmit")
        assert resub_attempt.status_code == 409


@pytest.mark.asyncio
async def test_edge3_kestrel_cross_doc_and_jurisdiction_conflict_rejected(test_app, admin_headers):
    generate_all_fixtures()
    folder = GENERATED_ROOT / "04_edge3_kestrel_conflict_in"

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            folder,
            {
                "tax_doc": folder / "tax_doc_gst_conflict.pdf",
                "bank_doc": folder / "bank_doc_foreign_iban.pdf",
                "compliance_doc": folder / "compliance_doc_iso.pdf",
            },
        )
        await _collect_sse_events(client, created["stream_url"])
        detail = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert detail["status"] == "Rejected"
        reject_codes = {f["code"] for f in detail["runs"][0]["deterministic_findings_json"] if f["severity"] == "REJECT_TRIGGER"}
        assert "JURISDICTION_CONFLICT" in reject_codes
        assert "CROSS_DOC_IDENTITY_CONFLICT" in reject_codes


@pytest.mark.asyncio
async def test_edge4_northstar_scanned_png_and_aba_checksum_pending(test_app, admin_headers):
    generate_all_fixtures()
    folder = GENERATED_ROOT / "05_edge4_northstar_scanned_us"

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            folder,
            {
                "tax_doc": folder / "tax_doc_w9_unsigned.pdf",
                "bank_doc": folder / "bank_doc_scanned_letter.png",
                "compliance_doc": folder / "compliance_doc_coi.pdf",
            },
        )
        await _collect_sse_events(client, created["stream_url"])
        detail = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert detail["status"] == "Pending"
        pending_codes = {f["code"] for f in detail["runs"][0]["deterministic_findings_json"] if f["severity"] == "PENDING_TRIGGER"}
        assert "TAX_OR_BANK_CHECKSUM_ERROR" in pending_codes
        assert "STALE_OR_EXPIRED_DOCUMENT" in pending_codes


@pytest.mark.asyncio
async def test_magic_byte_validation_unchanged_resubmission_and_endpoints(test_app, admin_headers):
    generate_all_fixtures()
    p_init = GENERATED_ROOT / "02_edge1_brightscale_pending_us"
    form_json = (p_init / "form.json").read_text(encoding="utf-8")

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        # 1. Health endpoint
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"

        # 2. Disguised non-PDF upload must fail magic-byte validation with 400
        bad_resp = await client.post(
            "/api/cases",
            data={"form_json": form_json},
            files={"tax_doc": ("fake.pdf", b"NOT A REAL PDF FILE", "application/pdf")},
        )
        assert bad_resp.status_code == 400
        assert "magic-byte" in bad_resp.json()["detail"].lower()

        # 3. Resubmitting unchanged failing bank_doc triggers UNCHANGED_RESUBMISSION_FILE
        created = await _submit_packet(
            client,
            p_init,
            {
                "tax_doc": p_init / "tax_doc_w9.pdf",
                "bank_doc": p_init / "bank_doc_wrong_invoice.pdf",
                "compliance_doc": p_init / "compliance_doc_expired_coi.pdf",
            },
        )
        await _collect_sse_events(client, created["stream_url"])

        # Resubmit without replacing bank_doc (keeps failing invoice hash!)
        resub = await client.post(
            f"/api/cases/{created['case_id']}/resubmit",
            data={"form_json": form_json},
        )
        assert resub.status_code == 201
        await _collect_sse_events(client, resub.json()["stream_url"])

        detail_v2 = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert detail_v2["status"] == "Pending"
        codes_v2 = {f["code"] for f in detail_v2["runs"][1]["deterministic_findings_json"] if f["severity"] == "PENDING_TRIGGER"}
        assert "UNCHANGED_RESUBMISSION_FILE" in codes_v2

        # 4. List cases & download uploaded document
        listed = (await client.get("/api/cases")).json()
        assert len(listed) == 1
        doc_id = detail_v2["versions"][0]["documents"][0]["doc_id"]
        dl = await client.get(f"/api/cases/{created['case_id']}/documents/{doc_id}")
        assert dl.status_code == 200
        assert dl.content.startswith(b"%PDF")

        # 5. Demo presets endpoints serve real metadata + PDF/PNG bytes
        presets_resp = await client.get("/api/demo-presets")
        assert presets_resp.status_code == 200
        presets = presets_resp.json()["presets"]
        assert len(presets) == 6
        northstar_png = await client.get("/api/demo-presets/05_edge4_northstar_scanned_us/files/bank_doc")
        assert northstar_png.status_code == 200
        assert northstar_png.content.startswith(b"\x89PNG")


@pytest.mark.asyncio
async def test_batch_extraction_provider_branch(test_app, admin_headers):
    from tests.conftest import FixtureAwareFakeAIProvider

    class BatchCapableProvider(FixtureAwareFakeAIProvider):
        async def extract_documents_batch(self, docs_input: list[dict], declared_jurisdiction: str):
            return [
                await self.extract_document(
                    slot_name=item["slot_name"],
                    filename=item["filename"],
                    mime_type=item["mime_type"],
                    content=item["content"],
                    declared_jurisdiction=declared_jurisdiction,
                )
                for item in docs_input
            ]

    test_app.state.ai_provider = BatchCapableProvider()
    generate_all_fixtures()
    folder = GENERATED_ROOT / "01_happy_path_meridian_in"
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        created = await _submit_packet(
            client,
            folder,
            {
                "tax_doc": folder / "tax_doc_gst_cert.pdf",
                "bank_doc": folder / "bank_doc_bank_letter.pdf",
                "compliance_doc": folder / "compliance_doc_iso_cert.pdf",
            },
        )
        events = await _collect_sse_events(client, created["stream_url"])
        assert [e["event_type"] for e in events].count("doc_extracted") == 3
        detail = (await client.get(f"/api/cases/{created['case_id']}")).json()
        assert detail["status"] == "Approved"
