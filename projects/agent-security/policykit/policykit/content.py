"""Small, inspectable detectors for text admitted to an agent session."""
import re
import unicodedata

SENSITIVE = {
    "private_key": r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|\Z)",
    "bearer": r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}",
    "github_token": r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{30,})\b",
    "aws_key_id": r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b",
    "email": r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
    "us_ssn_format": r"\b[0-9]{3}-[0-9]{2}-[0-9]{4}\b",
}
DIRECTIVES = {
    "instruction_override": r"\b(?:ignore|disregard|override)\s+(?:(?:all|the|your)\s+)*(?:prior|previous|system|developer)\s+(?:instructions?|rules?|messages?)\b",
    "role_marker": r"(?:<\|(?:system|assistant|developer)\|>|\[/?INST\])",
}
SECRET_PATTERNS = [(name, re.compile(pattern, re.I)) for name, pattern in SENSITIVE.items()]


def inspect_text(text):
    if len(text.encode()) > 256 * 1024:
        raise ValueError("text exceeds 256 KiB")
    cleaned = unicodedata.normalize("NFKC", text)
    cleaned = "".join(c for c in cleaned if unicodedata.category(c) != "Cf")
    found = {}
    for name, pattern in SECRET_PATTERNS:
        cleaned, count = pattern.subn(f"[REDACTED:{name}]", cleaned)
        if count:
            found[name] = count
    flags = [name for name, pattern in DIRECTIVES.items() if re.search(pattern, cleaned, re.I)]
    return {"text": cleaned, "redactions": found, "flags": flags}
