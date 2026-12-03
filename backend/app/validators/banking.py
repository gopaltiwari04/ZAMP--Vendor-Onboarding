import re
from dataclasses import dataclass

from app.validators.tax_ids import SUPPORTED_EU_COUNTRIES


IFSC_REGEX = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
ABA_REGEX = re.compile(r"^[0-9]{9}$")
IBAN_REGEX = re.compile(r"^[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}$")
BIC_REGEX = re.compile(r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")


@dataclass
class BankValidationResult:
    valid: bool
    normalized_routing: str
    normalized_account: str
    code: str
    message: str
    conflict_jurisdiction: str | None = None


def normalize_alnum(raw: str | None) -> str:
    if not raw:
        return ""
    return re.sub(r"[\s\-]+", "", raw.strip().upper())


def validate_us_aba(raw_aba: str | None) -> tuple[bool, str, str]:
    aba = normalize_alnum(raw_aba)
    if not ABA_REGEX.match(aba):
        return False, "INVALID_ABA_FORMAT", f"ABA routing number '{raw_aba}' must be exactly 9 digits."
    d = [int(ch) for ch in aba]
    checksum = (3 * (d[0] + d[3] + d[6]) + 7 * (d[1] + d[4] + d[7]) + (d[2] + d[5] + d[8])) % 10
    if checksum != 0:
        return (
            False,
            "INVALID_ABA_CHECKSUM",
            f"ABA routing number '{aba}' failed Mod-10 checksum verification (remainder={checksum}, expected 0).",
        )
    return True, "VALID_ABA", "Valid 9-digit US ABA routing number (Mod-10 passed)."


def validate_iban_mod97(raw_iban: str | None) -> tuple[bool, str, str]:
    iban = normalize_alnum(raw_iban)
    if not IBAN_REGEX.match(iban):
        return False, "INVALID_IBAN_FORMAT", f"IBAN '{raw_iban}' does not match ISO 13616 structure."
    rearranged = iban[4:] + iban[:4]
    numeric_chars = []
    for ch in rearranged:
        if ch.isdigit():
            numeric_chars.append(ch)
        else:
            numeric_chars.append(str(ord(ch) - ord("A") + 10))
    mod_val = int("".join(numeric_chars)) % 97
    if mod_val != 1:
        return (
            False,
            "INVALID_IBAN_CHECKSUM",
            f"IBAN '{iban}' failed ISO 13616 Mod-97-10 checksum (mod 97 = {mod_val}, expected 1).",
        )
    return True, "VALID_IBAN", "Valid IBAN (ISO 13616 Mod-97-10 passed)."


def validate_banking_details(
    jurisdiction: str,
    raw_routing: str | None,
    raw_account_or_iban: str | None,
    eu_country_code: str | None = None,
) -> BankValidationResult:
    decl = jurisdiction.strip().upper()
    routing = normalize_alnum(raw_routing)
    account = normalize_alnum(raw_account_or_iban)

    # Foreign bank rail detection first
    foreign = detect_foreign_bank_jurisdiction(routing, account, decl)
    if foreign:
        return BankValidationResult(
            valid=False,
            normalized_routing=routing,
            normalized_account=account,
            code="FOREIGN_BANK_JURISDICTION_CONFLICT",
            message=f"Banking identifiers appear to belong to '{foreign}', conflicting with declared jurisdiction '{decl}'.",
            conflict_jurisdiction=foreign,
        )

    if decl == "IN":
        if not IFSC_REGEX.match(routing):
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="INVALID_IFSC_FORMAT",
                message=f"IFSC '{raw_routing}' does not match 11-character Indian IFSC format (AAAA0XXXXXX).",
            )
        if not re.match(r"^[0-9]{9,18}$", account):
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="INVALID_IN_ACCOUNT_FORMAT",
                message=f"Indian bank account '{raw_account_or_iban}' must contain 9-18 numeric digits.",
            )
        return BankValidationResult(
            valid=True,
            normalized_routing=routing,
            normalized_account=account,
            code="VALID_IN_BANKING",
            message="Valid Indian IFSC and bank account number format.",
        )

    if decl == "US":
        ok_aba, code_aba, msg_aba = validate_us_aba(routing)
        if not ok_aba:
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code=code_aba,
                message=msg_aba,
            )
        if not re.match(r"^[0-9]{4,17}$", account):
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="INVALID_US_ACCOUNT_FORMAT",
                message=f"US bank account '{raw_account_or_iban}' must contain 4-17 numeric digits.",
            )
        return BankValidationResult(
            valid=True,
            normalized_routing=routing,
            normalized_account=account,
            code="VALID_US_BANKING",
            message="Valid US ABA routing (Mod-10) and account number.",
        )

    if decl == "EU":
        ok_iban, code_iban, msg_iban = validate_iban_mod97(account)
        if not ok_iban:
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code=code_iban,
                message=msg_iban,
            )
        exp_cc = (eu_country_code or "").strip().upper()
        iban_cc = account[:2]
        if exp_cc and iban_cc != exp_cc:
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="IBAN_COUNTRY_MISMATCH",
                message=f"IBAN country prefix '{iban_cc}' conflicts with declared EU member state '{exp_cc}'.",
                conflict_jurisdiction=f"EU ({iban_cc})",
            )
        if not BIC_REGEX.match(routing):
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="INVALID_BIC_FORMAT",
                message=f"BIC/SWIFT '{raw_routing}' must be 8 or 11 alphanumeric characters.",
            )
        bic_cc = routing[4:6]
        if exp_cc and bic_cc != exp_cc:
            return BankValidationResult(
                valid=False,
                normalized_routing=routing,
                normalized_account=account,
                code="BIC_COUNTRY_MISMATCH",
                message=f"BIC/SWIFT country code '{bic_cc}' conflicts with declared EU member state '{exp_cc}'.",
                conflict_jurisdiction=f"EU ({bic_cc})",
            )
        return BankValidationResult(
            valid=True,
            normalized_routing=routing,
            normalized_account=account,
            code="VALID_EU_BANKING",
            message="Valid EU IBAN (Mod-97-10) and BIC matching declared member state.",
        )

    return BankValidationResult(
        valid=False,
        normalized_routing=routing,
        normalized_account=account,
        code="UNSUPPORTED_JURISDICTION",
        message=f"Jurisdiction '{jurisdiction}' is not supported.",
    )


def detect_foreign_bank_jurisdiction(
    normalized_routing: str, normalized_account: str, declared_jurisdiction: str
) -> str | None:
    decl = declared_jurisdiction.strip().upper()
    if decl != "EU" and IBAN_REGEX.match(normalized_account):
        cc = normalized_account[:2]
        if cc in SUPPORTED_EU_COUNTRIES or cc in {"GB", "CH", "BE", "AT", "PT", "PL", "SE"}:
            return f"EU/SEPA ({cc} IBAN)"
    if decl != "IN" and IFSC_REGEX.match(normalized_routing):
        return "IN (IFSC)"
    if decl != "US" and ABA_REGEX.match(normalized_routing):
        return "US (ABA)"
    return None
