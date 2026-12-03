from datetime import date, datetime, timedelta

from app.config import settings
from app.schemas import ExtractedDocumentData, GateFinding


def parse_doc_date(raw: str | None) -> date | None:
    """Parse common date formats returned by document extraction into a date."""
    if not raw:
        return None
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d", "%B %d, %Y", "%b %d, %Y", "%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def evaluate_document_freshness(docs: list[ExtractedDocumentData], eval_date: date) -> list[GateFinding]:
    """Gate G4: Enforce document freshness, expiry, W-9 signature, and anti-future-date policy."""
    findings: list[GateFinding] = []
    inactive_statuses = {"cancelled", "canceled", "suspended", "inactive", "revoked", "struck off"}

    for doc in docs:
        issue_dt = parse_doc_date(doc.issue_date.value)
        expiry_dt = parse_doc_date(doc.expiry_date.value)

        # Future-dated tamper guard (1-day timezone tolerance)
        if issue_dt and issue_dt > eval_date + timedelta(days=1):
            findings.append(
                GateFinding(
                    gate_id="G4",
                    gate_name="Document Freshness & Status",
                    severity="REJECT_TRIGGER",
                    code="DOCUMENT_TAMPERING_SIGNAL",
                    field=f"{doc.slot_name}.issue_date",
                    summary=f"Document in '{doc.slot_name}' ({doc.classified_type}) has a future issue date ({issue_dt.isoformat()}).",
                    details={"issue_date": issue_dt.isoformat(), "eval_date": eval_date.isoformat()},
                )
            )
            continue

        # Registration status guard on tax certificates
        reg_status = (doc.registration_status.value or "").strip().lower()
        if reg_status in inactive_statuses:
            findings.append(
                GateFinding(
                    gate_id="G4",
                    gate_name="Document Freshness & Status",
                    severity="REJECT_TRIGGER",
                    code="DOCUMENT_TAMPERING_SIGNAL",
                    field=f"{doc.slot_name}.registration_status",
                    summary=f"Tax registration in '{doc.slot_name}' shows inactive/revoked status ('{doc.registration_status.value}').",
                    details={"registration_status": doc.registration_status.value},
                )
            )

        # Bank Verification Letter freshness (<= 180 days)
        if doc.classified_type == "BANK_VERIFICATION_LETTER":
            if not issue_dt:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.issue_date",
                        summary="Bank Verification Letter is missing a legible issue date (must be issued within 180 days).",
                    )
                )
            elif (eval_date - issue_dt).days > settings.bank_letter_max_age_days:
                age_days = (eval_date - issue_dt).days
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.issue_date",
                        summary=f"Bank Verification Letter was issued {age_days} days ago ({issue_dt.isoformat()}); policy requires <= {settings.bank_letter_max_age_days} days.",
                        details={"issue_date": issue_dt.isoformat(), "age_days": age_days, "max_days": settings.bank_letter_max_age_days},
                    )
                )
            else:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PASS",
                        code="BANK_LETTER_FRESH",
                        field=f"{doc.slot_name}.issue_date",
                        summary=f"Bank Verification Letter issue date ({issue_dt.isoformat()}) is within the 180-day window.",
                    )
                )

        # IRS W-9 signature & 365-day age guard
        if doc.classified_type == "IRS_W9":
            if doc.signature_present is not True:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.signature_present",
                        summary="IRS Form W-9 is missing a valid signature.",
                    )
                )
            elif not issue_dt:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.issue_date",
                        summary="IRS Form W-9 is missing a signature date (must be dated within 365 days).",
                    )
                )
            elif (eval_date - issue_dt).days > settings.w9_max_age_days:
                age_days = (eval_date - issue_dt).days
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.issue_date",
                        summary=f"IRS Form W-9 signature date ({issue_dt.isoformat()}) is {age_days} days old (max {settings.w9_max_age_days} days).",
                        details={"issue_date": issue_dt.isoformat(), "age_days": age_days},
                    )
                )
            else:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PASS",
                        code="W9_SIGNED_AND_FRESH",
                        field=f"{doc.slot_name}.issue_date",
                        summary=f"IRS W-9 is signed and dated within 365 days ({issue_dt.isoformat()}).",
                    )
                )

        # Compliance / Insurance Certificate expiry guard
        if doc.classified_type in {"INSURANCE_COI", "COMPLIANCE_CERT"}:
            if not expiry_dt:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.expiry_date",
                        summary=f"Compliance/Insurance certificate in '{doc.slot_name}' has no legible expiry date.",
                    )
                )
            elif expiry_dt < eval_date:
                findings.append(
                    GateFinding(
                        gate_id="G4",
                        gate_name="Document Freshness & Status",
                        severity="PENDING_TRIGGER",
                        code="STALE_OR_EXPIRED_DOCUMENT",
                        field=f"{doc.slot_name}.expiry_date",
                        summary=f"Compliance/Insurance certificate expired on {expiry_dt.isoformat()} (evaluated against {eval_date.isoformat()}).",
                        details={"expiry_date": expiry_dt.isoformat(), "eval_date": eval_date.isoformat()},
                    )
                )
            else:
                days_left = (expiry_dt - eval_date).days
                if days_left <= settings.coi_near_expiry_warn_days:
                    findings.append(
                        GateFinding(
                            gate_id="G4",
                            gate_name="Document Freshness & Status",
                            severity="WARN",
                            code="COI_NEAR_EXPIRY",
                            field=f"{doc.slot_name}.expiry_date",
                            summary=f"Compliance certificate expires in {days_left} days ({expiry_dt.isoformat()}); schedule renewal reminder.",
                            details={"expiry_date": expiry_dt.isoformat(), "days_remaining": days_left},
                        )
                    )
                else:
                    findings.append(
                        GateFinding(
                            gate_id="G4",
                            gate_name="Document Freshness & Status",
                            severity="PASS",
                            code="COMPLIANCE_CERT_ACTIVE",
                            field=f"{doc.slot_name}.expiry_date",
                            summary=f"Compliance certificate is active through {expiry_dt.isoformat()} ({days_left} days remaining).",
                        )
                    )

        # Tax cert explicit valid_until check if populated
        if doc.classified_type in {"GST_CERTIFICATE", "EU_VAT_CERT"} and expiry_dt and expiry_dt < eval_date:
            findings.append(
                GateFinding(
                    gate_id="G4",
                    gate_name="Document Freshness & Status",
                    severity="PENDING_TRIGGER",
                    code="STALE_OR_EXPIRED_DOCUMENT",
                    field=f"{doc.slot_name}.expiry_date",
                    summary=f"Tax certificate validity expired on {expiry_dt.isoformat()}.",
                )
            )

    return findings
