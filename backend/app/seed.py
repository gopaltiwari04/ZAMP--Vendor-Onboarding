import uuid
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.config import settings
from app.models import SanctionsWatchlist, User, VendorMasterRegistry
from app.validators.name_normalizer import normalize_entity_name


SEED_VENDORS = [
    {
        "vendor_code": "VND-2025-0101",
        "legal_name": "BlueRidge Consulting Inc.",
        "jurisdiction": "US",
        "tax_id": "47-2910482",
        "bank_routing_code": "021000021",
        "bank_account_number": "88401928374",
        "iban": None,
        "status": "Active",
    },
    {
        "vendor_code": "VND-2025-0102",
        "legal_name": "Sahyadri Industrial Packaging Private Limited",
        "jurisdiction": "IN",
        "tax_id": "27AAACS4921D1ZO",
        "bank_routing_code": "HDFC0001234",
        "bank_account_number": "50200018492011",
        "iban": None,
        "status": "Active",
    },
    {
        "vendor_code": "VND-2025-0103",
        "legal_name": "Rheinwerk Automation GmbH",
        "jurisdiction": "EU",
        "tax_id": "DE298471920",
        "bank_routing_code": "DEUTDEFF",
        "bank_account_number": None,
        "iban": "DE89370400440532013000",
        "status": "Active",
    },
]

SEED_SANCTIONS = [
    {
        "entry_id": "WL-OFAC-001",
        "entity_name": "Blackwater Horizon Trading FZE",
        "aliases": ["Horizon Blackwater Trading", "BW Horizon FZE"],
        "tax_id": "99-0001122",
        "bank_account_number": "991100228833",
        "iban": None,
        "source_list": "OFAC_SDN",
        "reason": "Sanctioned shell intermediary entity (OFAC SDN list match).",
    },
    {
        "entry_id": "WL-INT-002",
        "entity_name": "Vortex Phantom Suppliers Ltd",
        "aliases": ["Vortex Phantom LLC", "Phantom Supplies"],
        "tax_id": "29ZZZPS9999K1Z0",
        "bank_account_number": "000111222333",
        "iban": None,
        "source_list": "INTERNAL_FRAUD_BLACKLIST",
        "reason": "Previously flagged for forged bank verification letters and BEC redirection.",
    },
]


def seed_default_admin(db: Session) -> None:
    """Seed one default ops_admin user on startup if no users exist."""
    if db.query(User).count() > 0:
        return
    email = settings.seed_admin_email.strip().lower()
    password = settings.seed_admin_password
    if not email or not password:
        return
    db.add(
        User(
            id=f"USR-{uuid.uuid4().hex[:10].upper()}",
            email=email,
            full_name="Operations Admin",
            organization_name="VendorGate Procurement Ops",
            password_hash=hash_password(password),
            role="ops_admin",
            is_active=True,
        )
    )
    db.commit()


def seed_reference_data(db: Session) -> None:
    """Idempotently seed baseline VendorMasterRegistry, SanctionsWatchlist, and default admin."""
    for v in SEED_VENDORS:
        existing = db.get(VendorMasterRegistry, v["vendor_code"])
        if not existing:
            db.add(
                VendorMasterRegistry(
                    vendor_code=v["vendor_code"],
                    case_id=None,
                    legal_name=v["legal_name"],
                    normalized_legal_name=normalize_entity_name(v["legal_name"]),
                    jurisdiction=v["jurisdiction"],
                    tax_id=v["tax_id"].upper(),
                    bank_routing_code=v["bank_routing_code"],
                    bank_account_number=v["bank_account_number"],
                    iban=v["iban"],
                    status=v["status"],
                )
            )

    for w in SEED_SANCTIONS:
        existing = db.get(SanctionsWatchlist, w["entry_id"])
        if not existing:
            db.add(
                SanctionsWatchlist(
                    entry_id=w["entry_id"],
                    entity_name=w["entity_name"],
                    normalized_name=normalize_entity_name(w["entity_name"]),
                    aliases_json=w["aliases"],
                    tax_id=w["tax_id"],
                    bank_account_number=w["bank_account_number"],
                    iban=w["iban"],
                    source_list=w["source_list"],
                    reason=w["reason"],
                    active=True,
                )
            )
    db.commit()
    seed_default_admin(db)
