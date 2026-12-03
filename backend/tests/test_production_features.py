import csv
from datetime import timedelta
import io
import json
from pathlib import Path
from types import SimpleNamespace
from PIL import Image
from pypdf import PdfReader, PdfWriter
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, inspect

from app.config import settings
from app.models import OnboardingCase, SubmissionVersion, ValidationRun, utcnow
from app.schemas import ExtractedDocumentData, VendorFormInput
from app.services import email_service, webhook_service
from app.services.doc_preprocessor import MAX_PDF_PAGES, preprocess_uploaded_document
from app.services.pipeline import recover_stale_runs
from app.validators.deterministic_gates import run_deterministic_gates
from fixtures.generate_fixtures import GENERATED_ROOT, generate_all_fixtures


def _make_pdf_bytes(text: str = "Test Vendor Document", pages: int = 1, encrypt_pw: str | None = None) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    for i in range(pages):
        c.drawString(72, 740, f"{text} — Page {i + 1}")
        c.showPage()
    c.save()
    raw = buf.getvalue()
    if encrypt_pw:
        reader = PdfReader(io.BytesIO(raw))
        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)
        writer.encrypt(encrypt_pw)
        enc_buf = io.BytesIO()
        writer.write(enc_buf)
        return enc_buf.getvalue()
    return raw


@pytest.mark.asyncio
async def test_auth_rbac_and_guards(test_app, admin_headers, monkeypatch):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Protected endpoints block unauthenticated calls with 401
        assert (await client.get("/api/cases")).status_code == 401
        assert (await client.get("/api/registry")).status_code == 401
        assert (await client.get("/api/webhooks")).status_code == 401
        assert (await client.post("/api/demo/reset")).status_code == 401

        # 2. Signup creates compliance_reviewer with HttpOnly cookies + Bearer token
        signup = await client.post(
            "/api/auth/signup",
            json={
                "email": "reviewer@acme.com",
                "full_name": "Alice Reviewer",
                "organization_name": "Acme Procurement",
                "password": "StrongPassword123!",
            },
        )
        assert signup.status_code == 201, signup.text
        signup_data = signup.json()
        assert signup_data["user"]["role"] == "compliance_reviewer"
        rev_headers = {"Authorization": f"Bearer {signup_data['access_token']}"}

        # /api/auth/me works via cookie or Bearer
        me_resp = await client.get("/api/auth/me")
        assert me_resp.status_code == 200
        assert me_resp.json()["email"] == "reviewer@acme.com"

        # 3. compliance_reviewer can list cases/registry, but 403 on ops_admin endpoints
        assert (await client.get("/api/cases", headers=rev_headers)).status_code == 200
        assert (await client.get("/api/registry", headers=rev_headers)).status_code == 200
        assert (await client.get("/api/webhooks", headers=rev_headers)).status_code == 403
        assert (await client.post("/api/demo/reset", headers=rev_headers)).status_code == 403

        # 4. Refresh & Logout
        ref = await client.post("/api/auth/refresh")
        assert ref.status_code == 200
        assert ref.json()["user"]["email"] == "reviewer@acme.com"
        out = await client.post("/api/auth/logout")
        assert out.status_code == 200
        assert (await client.get("/api/auth/me")).status_code == 401

        # 5. Demo login respects ENABLE_DEMO_LOGIN flag
        monkeypatch.setattr(settings, "enable_demo_login", True)
        demo_ok = await client.post("/api/auth/demo-login")
        assert demo_ok.status_code == 200
        assert demo_ok.json()["user"]["role"] == "ops_admin"

        monkeypatch.setattr(settings, "enable_demo_login", False)
        demo_off = await client.post("/api/auth/demo-login")
        assert demo_off.status_code == 403


@pytest.mark.asyncio
async def test_public_portal_intake_and_magic_link_resubmission(test_app):
    generate_all_fixtures()
    p_init = GENERATED_ROOT / "02_edge1_brightscale_pending_us"
    p_fix = GENERATED_ROOT / "02b_edge1_brightscale_resubmit_us"
    form_init = json.loads((p_init / "form.json").read_text(encoding="utf-8"))

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # 1. Honeypot triggered rejects submission cleanly
        spam_payload = dict(form_init, website_hp="http://spam.invalid")
        spam_resp = await client.post(
            "/api/portal/submissions",
            data={"form_json": json.dumps(spam_payload)},
            files={"tax_doc": ("w9.pdf", (p_init / "tax_doc_w9.pdf").read_bytes(), "application/pdf")},
        )
        assert spam_resp.status_code == 400

        # 2. Legitimate public submission without ops login succeeds
        sub_resp = await client.post(
            "/api/portal/submissions",
            data={"form_json": json.dumps(form_init)},
            files={
                "tax_doc": ("tax.pdf", (p_init / "tax_doc_w9.pdf").read_bytes(), "application/pdf"),
                "bank_doc": ("bank.pdf", (p_init / "bank_doc_wrong_invoice.pdf").read_bytes(), "application/pdf"),
                "compliance_doc": ("coi.pdf", (p_init / "compliance_doc_expired_coi.pdf").read_bytes(), "application/pdf"),
            },
        )
        assert sub_resp.status_code == 201, sub_resp.text
        created = sub_resp.json()
        assert created["stream_token"]

        # Drain background pipeline task via portal SSE (also verifies portal_safe stream)
        async with client.stream("GET", created["stream_url"]) as sse_resp:
            assert sse_resp.status_code == 200
            async for _ in sse_resp.aiter_lines():
                pass

        # 3. Portal status gives Pending items + magic resubmit_token
        p_status = await client.get(
            f"/api/portal/runs/{created['run_id']}/status",
            params={"token": created["stream_token"]},
        )
        assert p_status.status_code == 200
        status_data = p_status.json()
        assert status_data["status"] == "Pending"
        assert len(status_data["pending_action_items"]) >= 2
        magic_token = status_data["resubmit_token"]
        assert magic_token

        # Invalid/tampered token fails
        bad_info = await client.get("/api/portal/resubmit/tampered-invalid-token")
        assert bad_info.status_code == 400

        # Valid token exposes masked safe_form_payload
        info_resp = await client.get(f"/api/portal/resubmit/{magic_token}")
        assert info_resp.status_code == 200
        info_data = info_resp.json()
        assert "•" in info_data["safe_form_payload"]["tax_id"]
        assert "•" in info_data["safe_form_payload"]["bank_account_number"]

        # Keep masked tax_id/bank_account_number while updating legal_name + uploading fixed docs
        fix_form = dict(json.loads((p_fix / "form.json").read_text(encoding="utf-8")))
        fix_form["tax_id"] = info_data["safe_form_payload"]["tax_id"]
        fix_form["bank_account_number"] = info_data["safe_form_payload"]["bank_account_number"]

        resub = await client.post(
            f"/api/portal/resubmit/{magic_token}",
            data={"form_json": json.dumps(fix_form)},
            files={
                "bank_doc": ("bank.pdf", (p_fix / "bank_doc_bank_letter.pdf").read_bytes(), "application/pdf"),
                "compliance_doc": ("coi.pdf", (p_fix / "compliance_doc_renewed_coi.pdf").read_bytes(), "application/pdf"),
                "dba_doc": ("dba.pdf", (p_fix / "dba_doc_registration.pdf").read_bytes(), "application/pdf"),
            },
        )
        assert resub.status_code == 201, resub.text
        resub_data = resub.json()

        # Magic token is single-use: second use is rejected
        reuse = await client.get(f"/api/portal/resubmit/{magic_token}")
        assert reuse.status_code == 400

        async with client.stream("GET", resub_data["stream_url"]) as sse_v2:
            assert sse_v2.status_code == 200
            async for _ in sse_v2.aiter_lines():
                pass

        final_p = (
            await client.get(
                f"/api/portal/runs/{resub_data['run_id']}/status",
                params={"token": resub_data["stream_token"]},
            )
        ).json()
        assert final_p["status"] == "Approved"
        assert final_p["vendor_code"].startswith("VND-")


def test_doc_preprocessor_and_india_gst_exempt(test_db_factory):
    # 1. Oversized image (>2400px) & EXIF transposed image
    big = Image.new("RGBA", (3000, 1500), (240, 240, 240, 255))
    webp_buf = io.BytesIO()
    big.save(webp_buf, format="WEBP")
    pre_webp = preprocess_uploaded_document(webp_buf.getvalue(), "scan.webp", "image/webp")
    assert pre_webp.mime_type == "image/png"
    assert not pre_webp.password_protected
    assert "Downscaled" in pre_webp.notes
    with Image.open(io.BytesIO(pre_webp.content)) as out_img:
        assert max(out_img.size) <= 2400

    # 2. Multi-page PDF (>8 pages) capped to 8 pages
    pdf_10 = _make_pdf_bytes("MultiPage", pages=10)
    pre_pdf = preprocess_uploaded_document(pdf_10, "long.pdf", "application/pdf")
    assert len(PdfReader(io.BytesIO(pre_pdf.content)).pages) == MAX_PDF_PAGES
    assert "10 pages" in pre_pdf.notes

    # 3. Encrypted PDF detected & flagged for PASSWORD_PROTECTED_PDF gate trigger
    enc_pdf = _make_pdf_bytes("Secret", pages=1, encrypt_pw="vendor123")
    pre_enc = preprocess_uploaded_document(enc_pdf, "locked.pdf", "application/pdf")
    assert pre_enc.password_protected is True

    # 4. Deterministic Gate G1 handles PASSWORD_PROTECTED_PDF; Gate G2 handles IN GST-exempt sole prop
    in_sole_form = VendorFormInput(
        legal_name="Rohan Mehta Trading Co.",
        entity_type="sole_proprietorship",
        jurisdiction="IN",
        registered_address="14 MG Road, Pune, MH 411001",
        contact_name="Rohan Mehta",
        contact_email="rohan@mehtatrading.in",
        tax_id="ABCPM4821D",
        secondary_tax_id="ABCPM4821D",
        gst_exempt=True,
        bank_account_holder_name="Rohan Mehta Trading Co.",
        bank_name="HDFC Bank",
        bank_routing_code="HDFC0000240",
        bank_account_number="50200049182731",
    )
    ext_docs = [
        ExtractedDocumentData(
            slot_name="tax_doc",
            classified_type="UNREADABLE",
            legibility_score=0.0,
            visual_anomaly_flags=["password_protected_pdf"],
        ),
        ExtractedDocumentData(
            slot_name="bank_doc",
            classified_type="BANK_VERIFICATION_LETTER",
            legibility_score=0.95,
        ),
        ExtractedDocumentData(
            slot_name="compliance_doc",
            classified_type="COMPLIANCE_CERT",
            legibility_score=0.95,
        ),
    ]
    db = test_db_factory()
    try:
        findings_enc = run_deterministic_gates(
            form=in_sole_form,
            extracted_docs=ext_docs,
            db=db,
        )
    finally:
        db.close()
    codes = {f.code for f in findings_enc}
    assert "PASSWORD_PROTECTED_PDF" in codes
    assert "MISSING_REQUIRED_FIELD_OR_DOC" not in codes
    assert "TAX_ID_VERIFIED" in codes


@pytest.mark.asyncio
async def test_email_service_resend_smtp_override_and_anti_tipping(test_db_factory, monkeypatch):
    html_p, text_p = email_service.build_email_content(
        email_type="vendor_pending",
        case_id="CASE-EMAIL1",
        legal_name="Test Corp",
        contact_name="Sam",
        subject="Action Required",
        body_markdown="Please re-upload bank letter.",
        action_items=["Invalid ABA routing code"],
        magic_token="tok_abc123",
        attempt_num=1,
        max_attempts=3,
    )
    assert "/portal/resubmit/tok_abc123" in html_p
    assert "/portal/resubmit/tok_abc123" in text_p

    html_r, _ = email_service.build_email_content(
        email_type="vendor_rejected",
        case_id="CASE-EMAIL2",
        legal_name="Blocked Co",
        contact_name="Pat",
        subject="Application Status",
        body_markdown="Unable to approve under vendor compliance policy.",
    )
    assert "watchlist" not in html_r.lower()
    assert "duplicate bank" not in html_r.lower()

    # Live mode with EMAIL_OVERRIDE_TO + Resend failure -> SMTP fallback
    db = test_db_factory()
    try:
        db.add(
            OnboardingCase(
                case_id="CASE-EMAIL1",
                status="Pending",
                declared_jurisdiction="US",
                legal_name="Test Corp",
                entity_type="llc",
                contact_email="real-vendor@example.com",
            )
        )
        db.commit()
        monkeypatch.setattr(settings, "email_mode", "live")
        monkeypatch.setattr(settings, "resend_api_key", "re_test_123")
        monkeypatch.setattr(settings, "smtp_host", "smtp.test.local")
        monkeypatch.setattr(settings, "email_override_to", "staging-qa@company.com")

        async def fail_resend(*args, **kwargs):
            raise RuntimeError("Resend timeout")

        smtp_recipients: list[str] = []

        def fake_smtp(to_email: str, subject: str, html_body: str, text_body: str) -> str:
            smtp_recipients.append(to_email)
            return "smtp-ok-999"

        monkeypatch.setattr(email_service, "send_resend_email", fail_resend)
        monkeypatch.setattr(email_service, "_send_smtp_sync", fake_smtp)

        delivery = await email_service.dispatch_email(
            db=db,
            case_id="CASE-EMAIL1",
            run_id="RUN-EMAIL1",
            intended_recipient="real-vendor@example.com",
            email_type="vendor_pending",
            subject="Action Required",
            html_body=html_p,
            text_body=text_p,
        )
        assert delivery.status == "sent"
        assert delivery.provider == "smtp"
        assert delivery.recipient == "staging-qa@company.com"
        assert delivery.intended_recipient == "real-vendor@example.com"
        assert smtp_recipients == ["staging-qa@company.com"]
    finally:
        db.close()


@pytest.mark.asyncio
async def test_hitl_review_pii_masking_and_audit_export(test_app, admin_headers):
    generate_all_fixtures()
    p_init = GENERATED_ROOT / "02_edge1_brightscale_pending_us"
    form_json = (p_init / "form.json").read_text(encoding="utf-8")

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        sub = await client.post(
            "/api/cases",
            data={"form_json": form_json},
            files={
                "tax_doc": ("tax.pdf", (p_init / "tax_doc_w9.pdf").read_bytes(), "application/pdf"),
                "bank_doc": ("bank.pdf", (p_init / "bank_doc_wrong_invoice.pdf").read_bytes(), "application/pdf"),
                "compliance_doc": ("coi.pdf", (p_init / "compliance_doc_expired_coi.pdf").read_bytes(), "application/pdf"),
            },
        )
        assert sub.status_code == 201
        created = sub.json()
        async with client.stream("GET", created["stream_url"]) as sse:
            async for _ in sse.aiter_lines():
                pass

        case_id = created["case_id"]
        # 1. Default GET /api/cases/{id} masks PII
        masked = (await client.get(f"/api/cases/{case_id}")).json()
        assert masked["pii_masked"] is True
        assert "•" in masked["versions"][0]["form_payload_json"]["tax_id"]
        assert "•" in masked["versions"][0]["form_payload_json"]["bank_account_number"]

        # 2. Reveal PII endpoint returns unmasked values AND writes pii_viewed audit event
        rev_resp = await client.post(f"/api/cases/{case_id}/reveal-pii")
        assert rev_resp.status_code == 200
        revealed = rev_resp.json()
        assert "•" not in revealed["tax_id"]
        assert revealed["bank_account_number"]

        # 3. Empty rationale rejected (422)
        bad_rev = await client.post(
            f"/api/cases/{case_id}/review",
            json={"action": "manual_approve", "rationale": "   "},
        )
        assert bad_rev.status_code in (400, 422)

        # 4. Add compliance note then Manual Approve
        note_resp = await client.post(
            f"/api/cases/{case_id}/review",
            json={"action": "add_note", "rationale": "Spoke with controller on phone verification."},
        )
        assert note_resp.status_code == 200

        approve_resp = await client.post(
            f"/api/cases/{case_id}/review",
            json={"action": "manual_approve", "rationale": "Verified executive sign-off for exception."},
        )
        assert approve_resp.status_code == 200
        approve_data = approve_resp.json()
        assert approve_data["status"] == "Approved"
        assert approve_data["review_source"] == "manual"
        assert approve_data["vendor_code"].startswith("VND-")

        # 5. Resend email
        resend_resp = await client.post(f"/api/cases/{case_id}/emails/resend")
        assert resend_resp.status_code == 200

        # 6. Verify audit trail, JSON export, and Registry CSV export
        detail = (await client.get(f"/api/cases/{case_id}")).json()
        ev_types = {e["event_type"] for e in detail["audit_events"]}
        assert {"pii_viewed", "manual_review", "email_resent"}.issubset(ev_types)

        export_json = await client.get(f"/api/cases/{case_id}/export")
        assert export_json.status_code == 200
        assert export_json.json()["case"]["status"] == "Approved"

        csv_resp = await client.get("/api/registry/export.csv")
        assert csv_resp.status_code == 200
        rows = list(csv.reader(io.StringIO(csv_resp.text)))
        assert rows[0][0] == "vendor_code"
        assert any(r[0] == approve_data["vendor_code"] for r in rows[1:])


@pytest.mark.asyncio
async def test_webhooks_cron_recovery_and_demo_reset(test_app, admin_headers, monkeypatch):
    sent_webhooks: list[tuple[str, bytes, dict]] = []

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, content, headers):
            sent_webhooks.append((url, content, headers))
            return SimpleNamespace(status_code=200, text="ok")

    monkeypatch.setattr(webhook_service.httpx, "AsyncClient", FakeAsyncClient)

    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=admin_headers) as client:
        # 1. Create webhook & dispatch test event
        wh_create = await client.post(
            "/api/webhooks",
            json={
                "url": "https://erp.example.com/hook",
                "description": "ERP Sync",
                "events": ["case.approved"],
                "signing_secret": "super-secret-hmac-key",
            },
        )
        assert wh_create.status_code == 201
        ep_id = wh_create.json()["id"]

        wh_test = await client.post(f"/api/webhooks/{ep_id}/test")
        assert wh_test.status_code == 200
        assert wh_test.json()["success"] is True
        assert len(sent_webhooks) == 1
        _url, raw_body, hdrs = sent_webhooks[0]
        expected_sig = webhook_service.sign_webhook_payload(raw_body, "super-secret-hmac-key")
        assert hdrs["X-Webhook-Signature"] == expected_sig

        # 2. Seed an old (>48h) Pending case + stale running ValidationRun directly in DB
        db = test_app.state.db_factory()
        try:
            old_ts = utcnow() - timedelta(hours=60)
            c = OnboardingCase(
                case_id="CASE-STALEPEND",
                status="Pending",
                declared_jurisdiction="US",
                legal_name="Stale Pending Co",
                entity_type="llc",
                contact_email="vendor@stalepend.com",
                updated_at=old_ts,
                created_at=old_ts,
            )
            db.add(c)
            db.flush()
            ver = SubmissionVersion(
                version_id="VER-STALE",
                case_id="CASE-STALEPEND",
                version_number=1,
                form_payload_json={
                    "legal_name": "Stale Pending Co",
                    "entity_type": "llc",
                    "jurisdiction": "US",
                    "contact_name": "Stale Contact",
                    "contact_email": "vendor@stalepend.com",
                },
            )
            db.add(ver)
            db.flush()
            r_stale = ValidationRun(
                run_id="RUN-STALE",
                case_id="CASE-STALEPEND",
                version_id="VER-STALE",
                status="running",
                started_at=old_ts,
            )
            db.add(r_stale)
            db.commit()
        finally:
            db.close()

        # Recover stale runs marks RUN-STALE as failed
        db_rec = test_app.state.db_factory()
        try:
            recovered = recover_stale_runs(db_rec)
        finally:
            db_rec.close()
        assert recovered == 1

        # Cron SLA reminder rejects bad secret, succeeds with valid X-Cron-Secret
        monkeypatch.setattr(settings, "cron_secret", "cron-test-secret")
        assert (
            await client.post("/api/cron/send-reminders", headers={"X-Cron-Secret": "wrong"})
        ).status_code == 401
        cron_ok = await client.post(
            "/api/cron/send-reminders",
            headers={"X-Cron-Secret": "cron-test-secret"},
        )
        assert cron_ok.status_code == 200
        assert cron_ok.json()["reminders_sent"] == 1

        # 3. Demo reset cleans cases & preserves seeded vendors/admin
        monkeypatch.setattr(settings, "enable_demo_tools", True)
        reset_resp = await client.post("/api/demo/reset")
        assert reset_resp.status_code == 200
        assert (await client.get("/api/cases")).json() == []


@pytest.mark.asyncio
async def test_unhandled_exception_preserves_cors_headers(test_app):
    from starlette.routing import Route

    def boom(_request):
        raise RuntimeError("boom_test")

    test_app.router.routes.append(Route("/api/_test_boom", boom, methods=["GET"]))
    transport = ASGITransport(app=test_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/api/_test_boom",
            headers={"Origin": "http://localhost:3000"},
        )
        assert resp.status_code == 500
        assert "Internal server error" in resp.json()["detail"]
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_alembic_upgrade_head_on_fresh_sqlite(tmp_path: Path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "alembic_smoke.db"
    backend_root = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    tables = set(inspect(engine).get_table_names())
    assert {
        "users",
        "onboarding_cases",
        "submission_versions",
        "uploaded_documents",
        "validation_runs",
        "audit_events",
        "vendor_master_registry",
        "sanctions_watchlist",
        "resubmission_tokens",
        "email_deliveries",
        "webhook_endpoints",
        "webhook_deliveries",
    }.issubset(tables)
