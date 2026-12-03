import asyncio
import json
from collections import defaultdict
from collections.abc import AsyncGenerator
from sqlalchemy.orm import Session

from app.models import AuditEvent, ValidationRun


class RunEventBus:
    """In-memory pub/sub paired with DB audit_events replay & tailing across workers."""

    def __init__(self) -> None:
        self._subscribers: dict[str, set[asyncio.Queue[dict | None]]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def subscribe(self, run_id: str) -> asyncio.Queue[dict | None]:
        queue: asyncio.Queue[dict | None] = asyncio.Queue()
        async with self._lock:
            self._subscribers[run_id].add(queue)
        return queue

    async def unsubscribe(self, run_id: str, queue: asyncio.Queue[dict | None]) -> None:
        async with self._lock:
            subs = self._subscribers.get(run_id)
            if subs and queue in subs:
                subs.remove(queue)
            if subs is not None and len(subs) == 0:
                self._subscribers.pop(run_id, None)

    async def publish(self, run_id: str, payload: dict) -> None:
        async with self._lock:
            queues = list(self._subscribers.get(run_id, ()))
        for q in queues:
            await q.put(payload)

    async def close_run(self, run_id: str) -> None:
        async with self._lock:
            queues = list(self._subscribers.get(run_id, ()))
        for q in queues:
            await q.put(None)


event_bus = RunEventBus()


def serialize_audit_event(ev: AuditEvent) -> dict:
    return {
        "event_id": ev.event_id,
        "case_id": ev.case_id,
        "run_id": ev.run_id,
        "event_type": ev.event_type,
        "stage": ev.stage,
        "from_state": ev.from_state,
        "to_state": ev.to_state,
        "actor": ev.actor,
        "message": ev.message,
        "details_json": ev.details_json or {},
        "timestamp": ev.timestamp.isoformat(),
    }


def _sanitize_for_portal(payload: dict) -> dict:
    """Redact internal fraud/watchlist/PII details before streaming to external vendor portal."""
    ev_type = payload.get("event_type")
    if ev_type == "gate_evaluated":
        details = payload.get("details_json") or {}
        if details.get("severity") == "REJECT_TRIGGER":
            return {
                **payload,
                "message": "Policy check completed under compliance review.",
                "details_json": {"gate_id": details.get("gate_id"), "severity": "REVIEW"},
            }
    if ev_type == "decision_made":
        details = payload.get("details_json") or {}
        if details.get("final_decision") == "Rejected":
            return {
                **payload,
                "message": "Final decision: Rejected (not eligible under vendor compliance policy).",
                "details_json": {"final_decision": "Rejected"},
            }
    if ev_type == "ai_reasoning_completed":
        return {
            **payload,
            "message": "Entity verification completed.",
            "details_json": {},
        }
    return payload


def format_sse_frame(payload: dict) -> str:
    ev_id = payload.get("event_id", "")
    ev_type = payload.get("event_type", "message")
    data = json.dumps(payload)
    return f"id: {ev_id}\nevent: {ev_type}\ndata: {data}\n\n"


async def stream_run_events(
    run_id: str,
    db_factory,
    last_event_id: int = 0,
    portal_safe: bool = False,
) -> AsyncGenerator[str, None]:
    """
    Replay persisted audit_events for `run_id`, then tail live events (and DB fallback for multi-worker)
    until run completion or failure.
    """
    queue = await event_bus.subscribe(run_id)
    seen_ids: set[int] = set()
    max_seen_id = last_event_id
    terminal_event_types = {"run_completed", "run_failed"}
    done = False

    def _emit_payload(raw_payload: dict) -> str:
        out = _sanitize_for_portal(raw_payload) if portal_safe else raw_payload
        return format_sse_frame(out)

    try:
        db: Session = db_factory()
        try:
            persisted = (
                db.query(AuditEvent)
                .filter(AuditEvent.run_id == run_id, AuditEvent.event_id > last_event_id)
                .order_by(AuditEvent.event_id.asc())
                .all()
            )
            for ev in persisted:
                seen_ids.add(ev.event_id)
                max_seen_id = max(max_seen_id, ev.event_id)
                yield _emit_payload(serialize_audit_event(ev))
                if ev.event_type in terminal_event_types:
                    done = True

            if not done:
                run = db.get(ValidationRun, run_id)
                if run and run.status in {"completed", "failed"}:
                    done = True
        finally:
            db.close()

        keepalive_ticks = 0
        while not done:
            try:
                item = await asyncio.wait_for(queue.get(), timeout=1.5)
            except asyncio.TimeoutError:
                # Multi-worker safety: check DB for newly persisted events from another worker
                db = db_factory()
                try:
                    missed = (
                        db.query(AuditEvent)
                        .filter(AuditEvent.run_id == run_id, AuditEvent.event_id > max_seen_id)
                        .order_by(AuditEvent.event_id.asc())
                        .all()
                    )
                    for ev in missed:
                        if ev.event_id not in seen_ids:
                            seen_ids.add(ev.event_id)
                            max_seen_id = max(max_seen_id, ev.event_id)
                            yield _emit_payload(serialize_audit_event(ev))
                            if ev.event_type in terminal_event_types:
                                done = True
                    if not done:
                        run = db.get(ValidationRun, run_id)
                        if run and run.status in {"completed", "failed"}:
                            done = True
                finally:
                    db.close()
                keepalive_ticks += 1
                if not done and keepalive_ticks % 10 == 0:
                    yield ": keepalive\n\n"
                continue

            if item is None:
                break

            ev_id = item.get("event_id")
            if isinstance(ev_id, int):
                if ev_id in seen_ids:
                    continue
                seen_ids.add(ev_id)
                max_seen_id = max(max_seen_id, ev_id)

            yield _emit_payload(item)
            if item.get("event_type") in terminal_event_types:
                break
    finally:
        await event_bus.unsubscribe(run_id, queue)
