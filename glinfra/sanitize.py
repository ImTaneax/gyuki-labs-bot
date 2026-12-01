"""Remove personal data and secrets from user-supplied logs before anything is
posted publicly or turned into a GitHub issue."""
from __future__ import annotations

import re

_RULES: list[tuple[re.Pattern, str]] = [
    # Discord bot tokens / webhook URLs
    (re.compile(r"https://(?:ptb\.|canary\.)?discord(?:app)?\.com/api/webhooks/\d+/[\w-]+"), "<discord-webhook>"),
    (re.compile(r"\b[MNO][\w-]{23,25}\.[\w-]{6}\.[\w-]{27,38}\b"), "<discord-token>"),
    # GitHub tokens
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "<github-token>"),
    (re.compile(r"\bgithub_pat_[A-Za-z0-9_]{40,}\b"), "<github-token>"),
    # generic key=value secrets
    (re.compile(r"(?i)\b(password|passwd|pwd|token|secret|api[_-]?key|authorization)\s*[:=]\s*\S+"), r"\1=<redacted>"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"), "Bearer <redacted>"),
    # e-mail addresses
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<email>"),
    # Windows user profile paths: C:\Users\<name>\  and /Users/<name>/ /home/<name>/
    (re.compile(r"(?i)([A-Z]:\\Users\\)[^\\/\s\"']+"), r"\1<user>"),
    (re.compile(r"(/(?:Users|home)/)[^/\s\"']+"), r"\1<user>"),
    # IPv4 (keep loopback)
    (re.compile(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b"), "<ip>"),
    # MAC addresses
    (re.compile(r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b"), "<mac>"),
    # Windows machine names in typical log forms
    (re.compile(r"(?i)\b(COMPUTERNAME|USERNAME|USERDOMAIN)\s*[=:]\s*\S+"), r"\1=<redacted>"),
]


def sanitize(text: str, extra_names: tuple[str, ...] = ()) -> str:
    """Return text with secrets and personal data replaced by placeholders.

    ``extra_names`` are literal strings (e.g. the reporter's Discord username)
    that are also removed.
    """
    out = text or ""
    for pattern, repl in _RULES:
        out = pattern.sub(repl, out)
    for name in extra_names:
        if name and len(name) >= 3:
            out = re.sub(re.escape(name), "<user>", out, flags=re.IGNORECASE)
    return out


def contains_secret(text: str) -> bool:
    return sanitize(text) != (text or "")
