import re
from difflib import SequenceMatcher


SUFFIX_REPLACEMENTS: list[tuple[str, str]] = [
    (r"\bpvt\.?\s+ltd\.?\b", "private limited"),
    (r"\bpvt\.?\s+limited\b", "private limited"),
    (r"\bp\.?\s*ltd\.?\b", "private limited"),
    (r"\bprivate\s+ltd\.?\b", "private limited"),
    (r"\bltd\.?\b", "limited"),
    (r"\binc\.?\b", "incorporated"),
    (r"\bcorp\.?\b", "corporation"),
    (r"\bl\.?\s*l\.?\s*c\.?\b", "limited liability company"),
    (r"\bl\.?\s*l\.?\s*p\.?\b", "limited liability partnership"),
    (r"\bco\.?\b", "company"),
]

LEGAL_STOPWORDS = {
    "private",
    "limited",
    "incorporated",
    "corporation",
    "liability",
    "company",
    "partnership",
    "llc",
    "llp",
    "inc",
    "ltd",
    "pvt",
    "corp",
    "gmbh",
    "sas",
    "bv",
    "ag",
    "sarl",
    "srl",
    "sl",
    "the",
    "and",
}


def normalize_entity_name(name: str | None) -> str:
    """Normalize corporate entity name for deterministic Tier-1 comparison."""
    if not name:
        return ""
    s = name.lower().strip()
    s = s.replace("&", " and ")
    # Replace punctuation with spaces
    s = re.sub(r"[.,'\"/()\-_]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    for pattern, repl in SUFFIX_REPLACEMENTS:
        s = re.sub(pattern, repl, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def extract_core_tokens(name: str | None) -> list[str]:
    """Return meaningful brand/entity tokens excluding standard legal suffixes."""
    norm = normalize_entity_name(name)
    return [tok for tok in norm.split() if tok and tok not in LEGAL_STOPWORDS]


def entity_similarity(name_a: str | None, name_b: str | None) -> float:
    """Compute similarity ratio [0..1] over normalized names and core tokens."""
    norm_a = normalize_entity_name(name_a)
    norm_b = normalize_entity_name(name_b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    seq_score = SequenceMatcher(None, norm_a, norm_b).ratio()
    core_a = " ".join(extract_core_tokens(name_a))
    core_b = " ".join(extract_core_tokens(name_b))
    core_score = SequenceMatcher(None, core_a, core_b).ratio() if core_a and core_b else 0.0
    return max(seq_score, core_score)
