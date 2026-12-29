"""Best-effort secret redaction for logs and structured text.

Pattern based: it catches common token shapes and key=value secrets; it is not a guarantee.
Callers must also keep secrets out of argv and the child environment (see process.py).
"""
import re

PLACEHOLDER = "[REDACTED]"

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{12,}"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)"),
]
# key[:=]value where the key looks secret-bearing and the value is at least 8 characters.
_KEYED = re.compile(
    r"""(?ix)
    (?P<key>[A-Za-z0-9_.-]*(?:api[_-]?key|secret|passw(?:or)?d|authorization|access[_-]?token|refresh[_-]?token|auth[_-]?token|oauth[_-]?token|client[_-]?secret|token(?!s))[A-Za-z0-9_.-]*)
    (?P<sep>["']?\s*[:=]\s*["']?)
    (?![0-9.]+(?:[\s"',;}]|$))   # a purely numeric value is a count, not a secret
    (?P<val>[^\s"',;}]{8,})
    """
)


def redact_text(text):
    """Return (redacted_text, number_of_replacements)."""
    count = 0

    def sub_keyed(match):
        nonlocal count
        count += 1
        return match.group("key") + match.group("sep") + PLACEHOLDER

    text = _KEYED.sub(sub_keyed, text)
    for pattern in _PATTERNS:
        text, n = pattern.subn(PLACEHOLDER, text)
        count += n
    return text, count


def redact_bytes(data):
    text = data.decode("utf-8", errors="replace")
    redacted, count = redact_text(text)
    return redacted.encode("utf-8"), count


def contains_secret(text):
    return redact_text(text)[1] > 0
