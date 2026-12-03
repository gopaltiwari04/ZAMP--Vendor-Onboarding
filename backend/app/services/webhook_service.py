import hashlib
import hmac
import json
import uuid
import httpx
from sqlalchemy.orm import Session

from app.config import settings
from app.models import WebhookDelivery, WebhookEndpoint


def sign_webhook_payload(payload_bytes: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), payload_bytes, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


async def deliver_to_endpoint(
    db: Session,
    endpoint: WebhookEndpoint,
    event_type: str,
    payload: dict,
    case_id: str | None = None,
) -> WebhookDelivery:
    raw_body = json.dumps(payload, default=str).encode("utf-8")
    secret = endpoint.signing_secret or settings.webhook_signing_secret
    signature = sign_webhook_payload(raw_body, secret)

    headers = {
        "Content-Type": "application/json",
        "X-Webhook-Event": event_type,
        "X-Webhook-Signature": signature,
    }

    http_status: int | None = None
    success = False
    error_msg: str | None = None
    attempts = 0

    async with httpx.AsyncClient(timeout=10.0) as client:
        for attempt in range(1, 3):
            attempts = attempt
            try:
                resp = await client.post(endpoint.url, content=raw_body, headers=headers)
                http_status = resp.status_code
                if 200 <= resp.status_code < 300:
                    success = True
                    error_msg = None
                    break
                error_msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
                if resp.status_code < 500:
                    break
            except Exception as exc:
                error_msg = str(exc)

    delivery = WebhookDelivery(
        id=f"WHKDEL-{uuid.uuid4().hex[:10].upper()}",
        endpoint_id=endpoint.id,
        case_id=case_id,
        event_type=event_type,
        payload_json=payload,
        http_status=http_status,
        success=success,
        error_message=error_msg,
        attempt_count=attempts,
    )
    db.add(delivery)
    db.commit()
    db.refresh(delivery)
    return delivery


async def dispatch_webhooks_for_event(
    db: Session,
    event_type: str,
    case_id: str,
    payload: dict,
) -> list[WebhookDelivery]:
    endpoints = db.query(WebhookEndpoint).filter(WebhookEndpoint.is_active.is_(True)).all()
    results: list[WebhookDelivery] = []
    for ep in endpoints:
        subscribed = ep.events_json or []
        if "*" in subscribed or event_type in subscribed:
            d = await deliver_to_endpoint(db, ep, event_type, payload, case_id=case_id)
            results.append(d)
    return results
