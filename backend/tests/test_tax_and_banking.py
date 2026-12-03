from app.validators.banking import validate_banking_details, validate_iban_mod97, validate_us_aba
from app.validators.name_normalizer import entity_similarity, normalize_entity_name
from app.validators.tax_ids import (
    calculate_gstin_checksum,
    detect_foreign_tax_id_jurisdiction,
    validate_eu_vat,
    validate_in_gstin,
    validate_in_pan,
    validate_us_ein,
)


def test_in_gstin_mod36_valid_and_invalid():
    assert validate_in_gstin("27AAPFU0939F1ZV", entity_type="partnership").valid is True
    computed = "29AABCM4821K1Z" + calculate_gstin_checksum("29AABCM4821K1Z")
    assert validate_in_gstin(computed, entity_type="private_limited").valid is True

    # Corrupt check digit
    bad = computed[:-1] + ("A" if computed[-1] != "A" else "B")
    res_bad = validate_in_gstin(bad, entity_type="private_limited")
    assert res_bad.valid is False
    assert res_bad.code == "INVALID_GSTIN_CHECKSUM"

    # Invalid state code 99
    bad_state = "99AABCM4821K1Z" + calculate_gstin_checksum("99AABCM4821K1Z")
    res_state = validate_in_gstin(bad_state, entity_type="private_limited")
    assert res_state.valid is False
    assert res_state.code == "INVALID_GSTIN_STATE_CODE"


def test_in_pan_personal_vs_corporate_conflict():
    personal_pan_gstin = "29BXYPK9182P1Z" + calculate_gstin_checksum("29BXYPK9182P1Z")
    res = validate_in_gstin(personal_pan_gstin, entity_type="private_limited")
    assert res.valid is False
    assert res.code == "PERSONAL_PAN_FOR_CORPORATE_ENTITY"

    assert validate_in_pan("BXYPK9182P", entity_type="sole_proprietorship").valid is True
    assert validate_in_pan("BXYPK9182P", entity_type="private_limited").valid is False


def test_us_ein_validation_and_ssn_rejection():
    assert validate_us_ein("84-3920174", entity_type="llc").valid is True
    assert validate_us_ein("00-1234567", entity_type="llc").code == "INVALID_EIN_PREFIX"
    assert validate_us_ein("123-45-6789", entity_type="corporation").code == "SSN_FORMAT_FOR_CORPORATE_ENTITY"


def test_us_aba_mod10_checksum():
    ok, code, _ = validate_us_aba("021000021")
    assert ok is True and code == "VALID_ABA"

    bad_ok, bad_code, _ = validate_us_aba("021000022")
    assert bad_ok is False and bad_code == "INVALID_ABA_CHECKSUM"


def test_eu_vat_and_iban_mod97():
    assert validate_eu_vat("DE298471920", expected_country="DE").valid is True
    assert validate_eu_vat("FR12345678901", expected_country="DE").code == "EU_VAT_COUNTRY_MISMATCH"

    ok_iban, code_iban, _ = validate_iban_mod97("DE89370400440532013000")
    assert ok_iban is True and code_iban == "VALID_IBAN"

    bad_iban, bad_code, _ = validate_iban_mod97("DE89370400440532013001")
    assert bad_iban is False and bad_code == "INVALID_IBAN_CHECKSUM"

    res_bic_mismatch = validate_banking_details("EU", "BNPAFRPP", "DE89370400440532013000", eu_country_code="DE")
    assert res_bic_mismatch.valid is False
    assert res_bic_mismatch.code == "BIC_COUNTRY_MISMATCH"


def test_foreign_jurisdiction_detection():
    assert detect_foreign_tax_id_jurisdiction("27AAPFU0939F1ZV", "US") == "IN"
    assert detect_foreign_tax_id_jurisdiction("DE298471920", "IN") == "EU (DE)"

    foreign_bank = validate_banking_details("IN", "DEUTDEFF", "DE89370400440532013000")
    assert foreign_bank.valid is False
    assert foreign_bank.code == "FOREIGN_BANK_JURISDICTION_CONFLICT"


def test_entity_name_normalization():
    assert normalize_entity_name("Meridian Precision Pvt. Ltd.") == normalize_entity_name(
        "MERIDIAN PRECISION PRIVATE LIMITED"
    )
    assert normalize_entity_name("Apex & Co., LLC") == normalize_entity_name("APEX AND CO LIMITED LIABILITY COMPANY")
    assert entity_similarity("Meridian Precision Components Pvt. Ltd.", "MERIDIAN PRECISION COMPONENTS PRIVATE LIMITED") == 1.0
