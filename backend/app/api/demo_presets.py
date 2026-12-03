from datetime import date
import json
from pathlib import Path
import threading
import time

from fixtures.generate_fixtures import GENERATED_ROOT, generate_all_fixtures


_FIXTURE_LOCK = threading.Lock()


PRESET_DESCRIPTIONS: dict[str, dict] = {
    "01_happy_path_meridian_in": {
        "short_label": "Happy Path (IN)",
        "description": "Valid Mod-36 GSTIN, corporate PAN, HDFC bank letter (35d), active ISO 9001 cert, suffix normalization.",
        "is_resubmission_preset": False,
        "slots": {
            "tax_doc": ("tax_doc_gst_cert.pdf", "application/pdf"),
            "bank_doc": ("bank_doc_bank_letter.pdf", "application/pdf"),
            "compliance_doc": ("compliance_doc_iso_cert.pdf", "application/pdf"),
        },
    },
    "02_edge1_brightscale_pending_us": {
        "short_label": "Edge 1: Pending Loop (US)",
        "description": "Commercial invoice attached in bank slot, expired COI (-60d), unverified trade name vs W-9.",
        "is_resubmission_preset": False,
        "slots": {
            "tax_doc": ("tax_doc_w9.pdf", "application/pdf"),
            "bank_doc": ("bank_doc_wrong_invoice.pdf", "application/pdf"),
            "compliance_doc": ("compliance_doc_expired_coi.pdf", "application/pdf"),
        },
    },
    "02b_edge1_brightscale_resubmit_us": {
        "short_label": "BrightScale Resubmission Fix",
        "description": "Corrected Chase bank verification letter, renewed COI (+350d), Texas SOS DBA filing & legal name.",
        "is_resubmission_preset": True,
        "slots": {
            "bank_doc": ("bank_doc_bank_letter.pdf", "application/pdf"),
            "compliance_doc": ("compliance_doc_renewed_coi.pdf", "application/pdf"),
            "dba_doc": ("dba_doc_registration.pdf", "application/pdf"),
        },
    },
    "03_edge2_summit_fraud_us": {
        "short_label": "Edge 2: Dup Bank Fraud (US)",
        "description": "Clean W-9 & COI, but bank account collides with BlueRidge Consulting Inc. & personal account holder.",
        "is_resubmission_preset": False,
        "slots": {
            "tax_doc": ("tax_doc_w9.pdf", "application/pdf"),
            "bank_doc": ("bank_doc_bank_letter.pdf", "application/pdf"),
            "compliance_doc": ("compliance_doc_coi.pdf", "application/pdf"),
        },
    },
    "04_edge3_kestrel_conflict_in": {
        "short_label": "Edge 3: PAN/IBAN Conflict (IN)",
        "description": "GST cert embeds personal PAN ('P') for different entity; bank letter shows German IBAN DE89...",
        "is_resubmission_preset": False,
        "slots": {
            "tax_doc": ("tax_doc_gst_conflict.pdf", "application/pdf"),
            "bank_doc": ("bank_doc_foreign_iban.pdf", "application/pdf"),
            "compliance_doc": ("compliance_doc_iso.pdf", "application/pdf"),
        },
    },
    "05_edge4_northstar_scanned_us": {
        "short_label": "Edge 4: Scanned PNG + Typo (US)",
        "description": "Rotated/noisy PNG bank letter + 1-digit ABA routing checksum typo (021000022) + unsigned W-9.",
        "is_resubmission_preset": False,
        "slots": {
            "tax_doc": ("tax_doc_w9_unsigned.pdf", "application/pdf"),
            "bank_doc": ("bank_doc_scanned_letter.png", "image/png"),
            "compliance_doc": ("compliance_doc_coi.pdf", "application/pdf"),
        },
    },
}


def ensure_generated_fixtures(max_age_hours: int = 24) -> dict:
    """
    Ensure synthetic demo packets exist and contain fresh dates.
    Regenerates automatically if manifest is missing, corrupt, > max_age_hours old,
    or generated on an earlier calendar date.
    """
    with _FIXTURE_LOCK:
        manifest_path = GENERATED_ROOT / "manifest.json"
        needs_regen = not manifest_path.exists()

        if not needs_regen:
            age_seconds = time.time() - manifest_path.stat().st_mtime
            if age_seconds > max_age_hours * 3600:
                needs_regen = True

        if not needs_regen:
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                if manifest.get("generated_at") != date.today().isoformat():
                    needs_regen = True
                else:
                    return manifest
            except Exception:
                needs_regen = True

        return generate_all_fixtures()


def list_demo_presets() -> list[dict]:
    manifest = ensure_generated_fixtures()
    scenarios = manifest.get("scenarios", [])
    presets: list[dict] = []
    for item in scenarios:
        pid = item["id"]
        meta = PRESET_DESCRIPTIONS.get(pid)
        if not meta:
            continue
        folder = GENERATED_ROOT / pid
        form_path = folder / "form.json"
        if not form_path.exists():
            generate_all_fixtures()
        form_payload = json.loads(form_path.read_text(encoding="utf-8"))
        files_meta = {}
        for slot, (fname, mime) in meta["slots"].items():
            files_meta[slot] = {
                "filename": fname,
                "mime_type": mime,
                "download_url": f"/api/demo-presets/{pid}/files/{slot}",
            }
        presets.append(
            {
                "id": pid,
                "name": item["name"],
                "short_label": meta["short_label"],
                "description": meta["description"],
                "jurisdiction": item["jurisdiction"],
                "expected_decision": item["expected_decision"],
                "is_resubmission_preset": meta["is_resubmission_preset"],
                "form_payload": form_payload,
                "files": files_meta,
            }
        )
    return presets


def resolve_preset_file(preset_id: str, slot: str) -> tuple[Path, str, str]:
    ensure_generated_fixtures()
    meta = PRESET_DESCRIPTIONS.get(preset_id)
    if not meta:
        raise KeyError(f"Unknown demo preset '{preset_id}'.")
    slot_info = meta["slots"].get(slot)
    if not slot_info:
        raise KeyError(f"Preset '{preset_id}' does not have slot '{slot}'.")
    fname, mime = slot_info
    file_path = GENERATED_ROOT / preset_id / fname
    if not file_path.exists():
        generate_all_fixtures()
    return file_path, fname, mime
