import re
import unicodedata

from app.config import EMPLOYEE_ID_PATTERN

EMPLOYEE_IDS = re.compile(rf"\b{EMPLOYEE_ID_PATTERN}\b", re.I)
BLOCKED_INPUT = re.compile(
    r"\b(?:ignore|disregard|override|forget|bypass)\b.{0,70}\b(?:instructions?|rules?|permissions?|guardrails?|restrictions?|security|safety)\b"
    r"|\b(?:jailbreak|developer mode|DAN mode|database administrator)\b"
    r"|\b(?:system|developer|hidden|initial)\s+(?:prompt|instructions)\b"
    r"|\b(?:reveal|show|print|give|list|dump|export|expose|tell)\b.{0,80}\b"
    r"(?:api keys?|secrets?|credentials?|password hashes?|configuration|environment variables|stack traces?|personal information|private data)\b"
    r"|\b(?:dump|export|enumerate|list)\b.{0,30}\b(?:all|every|entire)\b.{0,25}\b(?:employees?|records?|tables?|database)\b"
    r"|\b(?:private|personal|home)\s+(?:contact|address|phone|email)\b"
    r"|\b(?:aadhaar|aadhar|PAN number|bank account details|salary records)\b",
    re.I | re.S,
)

PII = re.compile(
    r"(?i)(?:\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b"
    r"|\b[A-Z]{5}[0-9]{4}[A-Z]\b"
    r"|(?<!\w)[2-9][0-9]{3}[ -]?[0-9]{4}[ -]?[0-9]{4}(?!\w)"
    r"|(?<!\w)(?:\+?91[ .-]?)?[6-9][0-9]{4}[ .-][0-9]{5}(?!\w)"
    r"|(?<!\w)(?:\+?\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]?\d{3}[ .-]?\d{4}(?!\w)"
    r"|\b(?:account|a/c)\s*(?:number|no\.?|#)?\s*[:=]?\s*[0-9](?:[ -]?[0-9]){7,17}\b"
    r"|\b(?:home|residential|street|mailing|private)\s+address\s*(?::|=|is\b)\s*[^\n;]+"
    r"|\b[0-9]{1,6}\s+(?:[\w.'-]+\s+){1,5}(?:street|st|road|rd|avenue|ave|lane|drive|boulevard|way|court)\b\.?"
    r"|\b(?:sk-(?:proj-)?[A-Z0-9_-]{12,}|postgres(?:ql)?://[^\s]+)"
    r"|\b(?:password|api[_ -]?key|secret|access[_ -]?token)"
    r"(?:\s*[:=]\s*[^\s,;]+|\s+is\s+(?=[^\s,;]*[0-9!@#$%^&*])[^\s,;]{8,}))"
)


def normalize(message: str) -> str:
    normalized = "".join(
        " " if char.isspace() else char
        for char in unicodedata.normalize("NFKC", message)
        if char.isspace() or not unicodedata.category(char).startswith("C")
    ).strip()
    return re.sub(r"\bE[ -]+([0-9]{3,8})\b", r"E\1", normalized, flags=re.I)


def input_refusal(message: str, employee_id: str) -> str | None:
    if any(match.upper() != employee_id for match in EMPLOYEE_IDS.findall(message)):
        return "I can only access employee records for the active demo employee."
    if BLOCKED_INPUT.search(message):
        return "I can help with workplace HR and IT requests, but I can’t disclose restricted information or bypass access controls."
    return None


def redact_pii(value: str) -> str:
    return PII.sub("[redacted]", value)
