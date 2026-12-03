import asyncio
from email.message import EmailMessage
import html
import smtplib
import uuid
import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.logging_config import logger
from app.models import EmailDelivery


def _render_html_email(
    title: str,
    subtitle: str,
    greeting: str,
    paragraphs: list[str],
    checklist: list[str] | None = None,
    cta_label: str | None = None,
    cta_url: str | None = None,
    badge_text: str | None = None,
    badge_color: str = "#0F172A",
    staging_notice: str | None = None,
) -> str:
    paras_html = "".join(
        f'<p style="margin:0 0 14px;color:#334155;font-size:14px;line-height:1.6;">{html.escape(p)}</p>'
        for p in paragraphs
    )
    list_html = ""
    if checklist:
        items = "".join(
            f'<li style="margin:0 0 6px;color:#78350F;font-size:13px;">{html.escape(item)}</li>'
            for item in checklist
        )
        list_html = (
            '<div style="background:#FFFBEB;border:1px solid #FDE68A;border-radius:8px;padding:14px 16px;margin:16px 0;">'
            '<div style="font-size:12px;font-weight:700;text-transform:uppercase;color:#92400E;margin-bottom:8px;">Action Items Required</div>'
            f'<ul style="margin:0;padding-left:18px;">{items}</ul>'
            "</div>"
        )

    cta_html = ""
    if cta_label and cta_url:
        cta_html = (
            '<div style="margin:22px 0 8px;">'
            f'<a href="{html.escape(cta_url)}" style="display:inline-block;background:#0F172A;color:#FFFFFF;text-decoration:none;font-weight:600;font-size:14px;padding:12px 22px;border-radius:8px;">'
            f"{html.escape(cta_label)}</a></div>"
        )

    staging_html = ""
    if staging_notice:
        staging_html = (
            '<div style="background:#EFF6FF;border:1px solid #BFDBFE;color:#1E40AF;font-size:12px;padding:10px 14px;border-radius:8px;margin-bottom:16px;">'
            f"{html.escape(staging_notice)}</div>"
        )

    badge_html = ""
    if badge_text:
        badge_html = (
            f'<span style="display:inline-block;background:{badge_color};color:#FFFFFF;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;margin-bottom:10px;">'
            f"{html.escape(badge_text)}</span>"
        )

    return f"""<!doctype html>
<html>
<body style="margin:0;padding:24px;background:#F8FAFC;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;">
  <div style="max-width:600px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
    <div style="background:#0F172A;padding:20px 24px;color:#FFFFFF;">
      <div style="font-size:16px;font-weight:700;">VendorGate Ops</div>
      <div style="font-size:12px;color:#94A3B8;margin-top:2px;">{html.escape(subtitle)}</div>
    </div>
    <div style="padding:24px;">
      {staging_html}
      {badge_html}
      <h2 style="margin:0 0 12px;color:#0F172A;font-size:18px;">{html.escape(title)}</h2>
      <p style="margin:0 0 14px;color:#334155;font-size:14px;">{html.escape(greeting)}</p>
      {paras_html}
      {list_html}
      {cta_html}
    </div>
    <div style="background:#F8FAFC;border-top:1px solid #E2E8F0;padding:14px 24px;font-size:11px;color:#64748B;">
      Automated Procurement Compliance Notification • Do not reply directly to unmonitored alerts.
    </div>
  </div>
</body>
</html>"""


def build_email_content(
    email_type: str,
    case_id: str,
    legal_name: str,
    contact_name: str,
    subject: str,
    body_markdown: str,
    action_items: list[str] | None = None,
    vendor_code: str | None = None,
    magic_token: str | None = None,
    attempt_num: int = 1,
    max_attempts: int = 3,
    trigger_codes: list[str] | None = None,
    staging_notice: str | None = None,
) -> tuple[str, str]:
    """Return (html_body, plain_text_body) for any of the 5 operational email templates."""
    fb = settings.frontend_base_url.rstrip("/")
    resubmit_url = f"{fb}/portal/resubmit/{magic_token}" if magic_token else None
    case_url = f"{fb}/cases/{case_id}"

    paragraphs = [p.strip() for p in body_markdown.split("\n\n") if p.strip()]
    if not paragraphs:
        paragraphs = [body_markdown]

    if email_type == "vendor_approved":
        html_body = _render_html_email(
            title=f"Vendor Onboarding Approved — {legal_name}",
            subtitle="Vendor Master Activation Notice",
            greeting=f"Hello {contact_name},",
            paragraphs=paragraphs + ([f"Assigned Vendor Master Code: {vendor_code}"] if vendor_code else []),
            badge_text="APPROVED",
            badge_color="#059669",
            staging_notice=staging_notice,
        )
    elif email_type in {"vendor_pending", "vendor_sla_reminder"}:
        badge = "SLA REMINDER" if email_type == "vendor_sla_reminder" else f"ACTION REQUIRED (ATTEMPT {attempt_num} OF {max_attempts})"
        html_body = _render_html_email(
            title=f"Action Required: {legal_name} ({case_id})",
            subtitle="Vendor Onboarding Remediation",
            greeting=f"Hello {contact_name},",
            paragraphs=paragraphs,
            checklist=action_items or [],
            cta_label="Fix & Resubmit Documents",
            cta_url=resubmit_url,
            badge_text=badge,
            badge_color="#D97706",
            staging_notice=staging_notice,
        )
    elif email_type == "vendor_rejected":
        html_body = _render_html_email(
            title=f"Vendor Application Status Update ({case_id})",
            subtitle="Procurement Compliance Review",
            greeting=f"Hello {contact_name},",
            paragraphs=paragraphs,
            badge_text="NOT APPROVED",
            badge_color="#E11D48",
            staging_notice=staging_notice,
        )
    else:  # internal_compliance_alert
        html_body = _render_html_email(
            title=f"Compliance & Risk Escalation: {legal_name} ({case_id})",
            subtitle="Internal Procurement Risk Alert",
            greeting="Procurement Risk & Compliance Team,",
            paragraphs=paragraphs,
            checklist=trigger_codes or [],
            cta_label="Open Case Audit Workspace",
            cta_url=case_url,
            badge_text="CRITICAL ESCALATION",
            badge_color="#BE123C",
            staging_notice=staging_notice,
        )

    lines = []
    if staging_notice:
        lines.append(f"[{staging_notice}]")
        lines.append("")
    lines.append(body_markdown)
    if action_items:
        lines.append("\nAction Items:")
        for item in action_items:
            lines.append(f"- {item}")
    if resubmit_url:
        lines.append(f"\nFix & Resubmit Documents: {resubmit_url}")
    if email_type == "internal_compliance_alert":
        lines.append(f"\nInspect Audit Case: {case_url}")
    return html_body, "\n".join(lines)


async def send_resend_email(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> str:
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {settings.resend_api_key.strip()}",
                "Content-Type": "application/json",
            },
            json={
                "from": settings.email_from,
                "to": [to_email],
                "subject": subject,
                "html": html_body,
                "text": text_body,
            },
        )
        if resp.status_code >= 400:
            raise RuntimeError(f"Resend API HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        return str(data.get("id") or "")


def _send_smtp_sync(to_email: str, subject: str, html_body: str, text_body: str) -> str:
    msg = EmailMessage()
    msg["From"] = settings.email_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=15) as smtp:
        smtp.ehlo()
        if settings.smtp_port in {587, 25}:
            try:
                smtp.starttls()
                smtp.ehlo()
            except smtplib.SMTPException:
                pass
        if settings.smtp_user.strip() and settings.smtp_password:
            smtp.login(settings.smtp_user.strip(), settings.smtp_password)
        smtp.send_message(msg)
    return f"smtp-{uuid.uuid4().hex[:10]}"


async def dispatch_email(
    db: Session,
    case_id: str,
    run_id: str | None,
    intended_recipient: str,
    email_type: str,
    subject: str,
    html_body: str,
    text_body: str,
) -> EmailDelivery:
    """
    Dispatch transactional email via Resend -> SMTP fallback (or log_only in dev mode),
    respecting EMAIL_OVERRIDE_TO in staging and recording EmailDelivery in DB.
    """
    override = settings.email_override_to.strip()
    actual_recipient = override if override else intended_recipient

    mode = settings.email_mode.strip().lower()
    provider = "log_only"
    provider_msg_id: str | None = None
    status_val = "logged"
    error_msg: str | None = None

    if mode == "live":
        errors: list[str] = []
        if settings.is_resend_configured:
            try:
                provider_msg_id = await send_resend_email(
                    actual_recipient, subject, html_body, text_body
                )
                provider = "resend"
                status_val = "sent"
            except Exception as exc:
                errors.append(f"Resend failed: {exc}")

        if status_val != "sent" and settings.smtp_host.strip():
            try:
                provider_msg_id = await asyncio.to_thread(
                    _send_smtp_sync, actual_recipient, subject, html_body, text_body
                )
                provider = "smtp"
                status_val = "sent"
            except Exception as exc:
                errors.append(f"SMTP failed: {exc}")

        if status_val != "sent":
            provider = "resend" if settings.is_resend_configured else ("smtp" if settings.smtp_host.strip() else "none")
            status_val = "failed"
            error_msg = "; ".join(errors) if errors else "EMAIL_MODE=live but neither RESEND_API_KEY nor SMTP_HOST is configured."

    record = EmailDelivery(
        id=f"EML-{uuid.uuid4().hex[:10].upper()}",
        case_id=case_id,
        run_id=run_id,
        recipient=actual_recipient,
        intended_recipient=intended_recipient,
        email_type=email_type,
        subject=subject,
        provider=provider,
        provider_message_id=provider_msg_id,
        status=status_val,
        error_message=error_msg,
        html_body=html_body,
        text_body=text_body,
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    logger.info(
        "Email processed",
        extra={
            "extra_data": {
                "case_id": case_id,
                "email_type": email_type,
                "provider": provider,
                "status": status_val,
            }
        },
    )
    return record
