"""PII masking helpers for safe list responses, audit logs, and default UI views."""


def mask_sensitive_value(value: str | None, keep_last: int = 4) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return s
    if len(s) <= keep_last:
        return "•" * len(s)
    return ("•" * max(4, len(s) - keep_last)) + s[-keep_last:]


def mask_form_payload(form_payload: dict) -> dict:
    masked = dict(form_payload)
    for field in ("tax_id", "secondary_tax_id", "bank_account_number"):
        if masked.get(field):
            masked[field] = mask_sensitive_value(str(masked[field]))
    return masked


def mask_extracted_doc(ext: dict | None) -> dict | None:
    if not ext:
        return ext
    out = dict(ext)
    for field in ("tax_id", "secondary_tax_id", "bank_account_number", "iban"):
        fobj = out.get(field)
        if isinstance(fobj, dict) and fobj.get("value"):
            fcopy = dict(fobj)
            fcopy["value"] = mask_sensitive_value(str(fcopy["value"]))
            fcopy["evidence_quote"] = "[Masked until PII revealed]"
            out[field] = fcopy
    return out
