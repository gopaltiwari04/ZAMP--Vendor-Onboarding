from datetime import date, timedelta

from app.schemas import (
    AIReasoningResult,
    ExtractedDocumentData,
    ExtractedFieldValue,
    GateFinding,
    VendorFormInput,
)
from app.validators.deterministic_gates import decide_final_outcome, run_deterministic_gates
from app.validators.freshness import evaluate_document_freshness
from app.validators.tax_ids import calculate_gstin_checksum


def _fv(val: str, conf: float = 0.97) -> ExtractedFieldValue:
    return ExtractedFieldValue(value=val, confidence=conf, evidence_quote=val)


def _base_us_form(today: date) -> VendorFormInput:
    return VendorFormInput(
        legal_name="Acme Robotics LLC",
        entity_type="llc",
        jurisdiction="US",
        registered_address="100 Main St, Austin, TX 78701",
        contact_name="Sam Lee",
        contact_email="sam@acmerobotics.io",
        tax_id="81-2345678",
        bank_account_holder_name="Acme Robotics LLC",
        bank_name="Chase Bank",
        bank_routing_code="021000021",
        bank_account_number="5551234567",
        submission_date=today,
    )


def _base_us_docs(today: date, bank_days_ago: int = 30, w9_days_ago: int = 30, coi_days_ahead: int = 120) -> list[ExtractedDocumentData]:
    return [
        ExtractedDocumentData(
            slot_name="tax_doc",
            classified_type="IRS_W9",
            legibility_score=0.96,
            legal_name=_fv("Acme Robotics LLC"),
            tax_id=_fv("81-2345678"),
            issue_date=_fv((today - timedelta(days=w9_days_ago)).isoformat()),
            signature_present=True,
        ),
        ExtractedDocumentData(
            slot_name="bank_doc",
            classified_type="BANK_VERIFICATION_LETTER",
            legibility_score=0.96,
            bank_account_holder_name=_fv("Acme Robotics LLC"),
            bank_routing_code=_fv("021000021"),
            bank_account_number=_fv("5551234567"),
            issue_date=_fv((today - timedelta(days=bank_days_ago)).isoformat()),
        ),
        ExtractedDocumentData(
            slot_name="compliance_doc",
            classified_type="INSURANCE_COI",
            legibility_score=0.96,
            legal_name=_fv("Acme Robotics LLC"),
            expiry_date=_fv((today + timedelta(days=coi_days_ahead)).isoformat()),
        ),
    ]


def test_freshness_boundaries():
    today = date(2026, 11, 27)
    # Exact boundary: 180d bank letter + 365d W9 + COI expiring in 20d -> PASS + WARN (no PENDING)
    docs_ok = _base_us_docs(today, bank_days_ago=180, w9_days_ago=365, coi_days_ahead=20)
    res_ok = evaluate_document_freshness(docs_ok, eval_date=today)
    assert not any(f.severity in {"PENDING_TRIGGER", "REJECT_TRIGGER"} for f in res_ok)
    assert any(f.severity == "WARN" and f.code == "COI_NEAR_EXPIRY" for f in res_ok)

    # Stale bank letter (181d), expired COI (-1d), stale W-9 (366d)
    docs_stale = _base_us_docs(today, bank_days_ago=181, w9_days_ago=366, coi_days_ahead=-1)
    res_stale = evaluate_document_freshness(docs_stale, eval_date=today)
    pending_items = [f for f in res_stale if f.severity == "PENDING_TRIGGER"]
    assert len(pending_items) == 3

    # Future-dated doc -> REJECT_TRIGGER
    docs_future = _base_us_docs(today, bank_days_ago=-5)
    res_future = evaluate_document_freshness(docs_future, eval_date=today)
    assert any(f.severity == "REJECT_TRIGGER" and f.code == "DOCUMENT_TAMPERING_SIGNAL" for f in res_future)


def test_watchlist_and_duplicate_bank_account_gates(test_db_factory):
    today = date(2026, 11, 27)
    db = test_db_factory()
    try:
        # 1. Duplicate bank account matching seeded BlueRidge Consulting Inc. (021000021 / 88401928374)
        form_dup = _base_us_form(today)
        form_dup.bank_account_number = "88401928374"
        docs_dup = _base_us_docs(today)
        docs_dup[1].bank_account_number = _fv("88401928374")
        findings_dup = run_deterministic_gates(form_dup, docs_dup, db, eval_date=today)
        assert any(f.severity == "REJECT_TRIGGER" and f.code == "DUPLICATE_BANK_ACCOUNT" for f in findings_dup)

        # 2. Sanctions watchlist fuzzy match
        form_sanc = _base_us_form(today)
        form_sanc.legal_name = "Blackwater Horizon Trading FZE"
        findings_sanc = run_deterministic_gates(form_sanc, _base_us_docs(today), db, eval_date=today)
        assert any(f.severity == "REJECT_TRIGGER" and f.code == "SANCTIONS_WATCHLIST_HIT" for f in findings_sanc)

        # 3. Duplicate active vendor same tax_id + same entity -> PENDING_TRIGGER
        form_same = _base_us_form(today)
        form_same.legal_name = "BlueRidge Consulting Inc."
        form_same.tax_id = "47-2910482"
        form_same.bank_account_number = "9999999999"
        findings_same = run_deterministic_gates(form_same, _base_us_docs(today), db, eval_date=today)
        assert any(f.severity == "PENDING_TRIGGER" and f.code == "DUPLICATE_ACTIVE_VENDOR" for f in findings_same)
    finally:
        db.close()


def test_decision_precedence_and_max_resubmissions():
    base_ai = AIReasoningResult(
        name_match_verdict="EXACT_OR_SUFFIX_EQUIVALENT",
        name_match_confidence=0.99,
        name_match_explanation="Exact match.",
        address_consistent=True,
        address_severity="PASS",
        address_explanation="Consistent.",
        forensic_findings=[],
        reasoning_summary="Clean.",
    )

    pending_f = GateFinding(gate_id="G4", gate_name="Freshness", severity="PENDING_TRIGGER", code="STALE_OR_EXPIRED_DOCUMENT", summary="Expired COI")
    reject_f = GateFinding(gate_id="G5", gate_name="Watchlist", severity="REJECT_TRIGGER", code="DUPLICATE_BANK_ACCOUNT", summary="Dup bank")
    warn_f = GateFinding(gate_id="G4", gate_name="Freshness", severity="WARN", code="COI_NEAR_EXPIRY", summary="15d left")

    # REJECT > PENDING > APPROVED
    dec_both, _ = decide_final_outcome([pending_f, reject_f], base_ai, resubmission_count=0)
    assert dec_both == "Rejected"

    dec_pend, _ = decide_final_outcome([pending_f, warn_f], base_ai, resubmission_count=2)
    assert dec_pend == "Pending"

    # Attempt cap: resubmission_count == 3 with unresolved PENDING_TRIGGER escalates to Rejected
    dec_cap, combined_cap = decide_final_outcome([pending_f], base_ai, resubmission_count=3)
    assert dec_cap == "Rejected"
    assert any(f.code == "MAX_RESUBMISSIONS_EXCEEDED" for f in combined_cap)

    # WARN only -> Approved
    dec_warn, _ = decide_final_outcome([warn_f], base_ai, resubmission_count=0)
    assert dec_warn == "Approved"

    # LLM date hallucination in forensic_findings must not override G4 deterministic date math
    from app.schemas import ForensicFinding
    hallucinated_ai = base_ai.model_copy(
        update={
            "forensic_findings": [
                ForensicFinding(
                    category="Timeline Anomaly",
                    severity="REJECT_TRIGGER",
                    code="TAX_DOC_FUTURE_ISSUE_DATE",
                    summary="2025-10-04 is after 2026-11-28",
                    evidence="2025-10-04",
                )
            ]
        }
    )
    dec_safe, _ = decide_final_outcome([], hallucinated_ai, resubmission_count=0)
    assert dec_safe == "Approved"
