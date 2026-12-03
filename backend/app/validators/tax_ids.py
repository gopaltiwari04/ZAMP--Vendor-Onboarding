import re
from dataclasses import dataclass


GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_REGEX = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
PAN_REGEX = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]{1}$")
EIN_REGEX = re.compile(r"^[0-9]{2}-?[0-9]{7}$")
SSN_DASHED_REGEX = re.compile(r"^[0-9]{3}-[0-9]{2}-[0-9]{4}$")

INVALID_US_EIN_PREFIXES = {
    "00", "07", "08", "09", "17", "18", "19", "28", "29",
    "49", "69", "70", "78", "79", "89", "96", "97",
}

EU_VAT_PATTERNS: dict[str, re.Pattern[str]] = {
    "DE": re.compile(r"^DE[0-9]{9}$"),
    "FR": re.compile(r"^FR[A-HJ-NP-Z0-9]{2}[0-9]{9}$"),
    "NL": re.compile(r"^NL[0-9]{9}B[0-9]{2}$"),
    "IE": re.compile(r"^IE([0-9]{7}[A-Z]{1,2}|[0-9][A-Z+*][0-9]{5}[A-Z])$"),
    "ES": re.compile(r"^ES[A-Z0-9][0-9]{7}[A-Z0-9]$"),
    "IT": re.compile(r"^IT[0-9]{11}$"),
}

SUPPORTED_EU_COUNTRIES = set(EU_VAT_PATTERNS.keys())

CORPORATE_ENTITY_TYPES = {"corporation", "llc", "private_limited", "partnership"}


@dataclass
class TaxValidationResult:
    valid: bool
    normalized: str
    code: str
    message: str
    conflict_jurisdiction: str | None = None


def normalize_tax_id(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", "", raw.strip().upper())


def calculate_gstin_checksum(first_14: str) -> str:
    """Calculate the 15th Mod-36 checksum character for an Indian GSTIN."""
    first_14 = first_14.strip().upper()
    if len(first_14) != 14:
        raise ValueError("GSTIN base must be 14 characters")
    total_sum = 0
    for idx, ch in enumerate(first_14):
        if ch not in GSTIN_CHARSET:
            raise ValueError(f"Invalid GSTIN character: {ch}")
        val = GSTIN_CHARSET.index(ch)
        factor = 2 if (idx % 2 != 0) else 1
        product = val * factor
        total_sum += (product // 36) + (product % 36)
    remainder = total_sum % 36
    check_idx = (36 - remainder) % 36
    return GSTIN_CHARSET[check_idx]


def validate_in_pan(raw_pan: str | None, entity_type: str | None = None) -> TaxValidationResult:
    pan = normalize_tax_id(raw_pan)
    if not pan or not PAN_REGEX.match(pan):
        return TaxValidationResult(
            valid=False,
            normalized=pan,
            code="INVALID_PAN_FORMAT",
            message=f"PAN '{raw_pan}' does not match Indian PAN format (AAAAA9999A).",
        )
    holder_type_char = pan[3]
    if entity_type in {"private_limited", "corporation"} and holder_type_char == "P":
        return TaxValidationResult(
            valid=False,
            normalized=pan,
            code="PERSONAL_PAN_FOR_CORPORATE_ENTITY",
            message=(
                f"PAN '{pan}' has 4th character 'P' (Individual/Personal), "
                f"which conflicts with corporate entity type '{entity_type}'."
            ),
        )
    if entity_type == "partnership" and holder_type_char not in {"F", "C"}:
        return TaxValidationResult(
            valid=False,
            normalized=pan,
            code="PAN_ENTITY_TYPE_MISMATCH",
            message=f"PAN '{pan}' holder code '{holder_type_char}' does not match partnership ('F').",
        )
    return TaxValidationResult(
        valid=True,
        normalized=pan,
        code="VALID_IN_PAN",
        message="Valid Indian PAN format and entity-type designation.",
    )


def validate_in_gstin(raw_gstin: str | None, entity_type: str | None = None) -> TaxValidationResult:
    gstin = normalize_tax_id(raw_gstin)
    if not gstin or not GSTIN_REGEX.match(gstin):
        return TaxValidationResult(
            valid=False,
            normalized=gstin,
            code="INVALID_GSTIN_FORMAT",
            message=f"GSTIN '{raw_gstin}' does not match 15-character Indian GSTIN structure.",
        )

    state_code = int(gstin[:2])
    if state_code < 1 or state_code > 38:
        return TaxValidationResult(
            valid=False,
            normalized=gstin,
            code="INVALID_GSTIN_STATE_CODE",
            message=f"GSTIN state prefix '{gstin[:2]}' is outside valid Indian state codes (01-38).",
        )

    expected_check = calculate_gstin_checksum(gstin[:14])
    if gstin[14] != expected_check:
        return TaxValidationResult(
            valid=False,
            normalized=gstin,
            code="INVALID_GSTIN_CHECKSUM",
            message=(
                f"GSTIN '{gstin}' failed Mod-36 checksum verification "
                f"(expected check character '{expected_check}', got '{gstin[14]}')."
            ),
        )

    embedded_pan = gstin[2:12]
    pan_res = validate_in_pan(embedded_pan, entity_type=entity_type)
    if not pan_res.valid:
        return TaxValidationResult(
            valid=False,
            normalized=gstin,
            code=pan_res.code,
            message=f"GSTIN embedded PAN '{embedded_pan}' conflict: {pan_res.message}",
        )

    return TaxValidationResult(
        valid=True,
        normalized=gstin,
        code="VALID_IN_GSTIN",
        message="Valid Indian GSTIN (format, state code, Mod-36 checksum, and embedded PAN).",
    )


def validate_us_ein(raw_ein: str | None, entity_type: str | None = None) -> TaxValidationResult:
    cleaned = normalize_tax_id(raw_ein)
    if entity_type in CORPORATE_ENTITY_TYPES and SSN_DASHED_REGEX.match(cleaned):
        return TaxValidationResult(
            valid=False,
            normalized=cleaned,
            code="SSN_FORMAT_FOR_CORPORATE_ENTITY",
            message=f"Tax ID '{raw_ein}' is formatted as an individual SSN (XXX-XX-XXXX) rather than a corporate EIN (XX-XXXXXXX).",
        )
    if not EIN_REGEX.match(cleaned):
        return TaxValidationResult(
            valid=False,
            normalized=cleaned,
            code="INVALID_EIN_FORMAT",
            message=f"US EIN '{raw_ein}' must match 9-digit format XX-XXXXXXX.",
        )
    digits = cleaned.replace("-", "")
    formatted = f"{digits[:2]}-{digits[2:]}"
    prefix = digits[:2]
    if prefix in INVALID_US_EIN_PREFIXES:
        return TaxValidationResult(
            valid=False,
            normalized=formatted,
            code="INVALID_EIN_PREFIX",
            message=f"US EIN prefix '{prefix}' is not an assigned IRS campus prefix.",
        )
    return TaxValidationResult(
        valid=True,
        normalized=formatted,
        code="VALID_US_EIN",
        message="Valid US EIN format and IRS prefix.",
    )


def validate_eu_vat(raw_vat: str | None, expected_country: str | None = None) -> TaxValidationResult:
    vat = normalize_tax_id(raw_vat)
    if len(vat) < 4:
        return TaxValidationResult(
            valid=False,
            normalized=vat,
            code="INVALID_EU_VAT_FORMAT",
            message=f"EU VAT '{raw_vat}' is too short or missing country prefix.",
        )
    country_prefix = vat[:2]
    exp_country = (expected_country or "").strip().upper()
    if exp_country and country_prefix.isalpha() and country_prefix != exp_country:
        return TaxValidationResult(
            valid=False,
            normalized=vat,
            code="EU_VAT_COUNTRY_MISMATCH",
            message=f"EU VAT country prefix '{country_prefix}' conflicts with declared EU country '{exp_country}'.",
            conflict_jurisdiction="EU_MISMATCH",
        )
    pattern = EU_VAT_PATTERNS.get(country_prefix)
    if not pattern:
        return TaxValidationResult(
            valid=False,
            normalized=vat,
            code="UNSUPPORTED_EU_VAT_COUNTRY",
            message=f"EU VAT country prefix '{country_prefix}' is not in supported EU member states {sorted(SUPPORTED_EU_COUNTRIES)}.",
        )
    if not pattern.match(vat):
        return TaxValidationResult(
            valid=False,
            normalized=vat,
            code="INVALID_EU_VAT_FORMAT",
            message=f"EU VAT '{vat}' does not match national syntax for '{country_prefix}'.",
        )
    return TaxValidationResult(
        valid=True,
        normalized=vat,
        code="VALID_EU_VAT",
        message=f"Valid EU VAT number for '{country_prefix}'.",
    )


def detect_foreign_tax_id_jurisdiction(raw_tax_id: str | None, declared_jurisdiction: str) -> str | None:
    """Detect if a tax ID clearly belongs to a different supported jurisdiction."""
    val = normalize_tax_id(raw_tax_id)
    if not val:
        return None
    decl = declared_jurisdiction.strip().upper()
    if decl != "IN" and (GSTIN_REGEX.match(val) or PAN_REGEX.match(val)):
        return "IN"
    if decl != "EU":
        for prefix, pat in EU_VAT_PATTERNS.items():
            if pat.match(val):
                return f"EU ({prefix})"
    if decl != "US" and re.match(r"^[0-9]{2}-[0-9]{7}$", val):
        return "US"
    return None
