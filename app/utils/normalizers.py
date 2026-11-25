"""Normalization helpers used for profile parsing and duplicate detection."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

# Words commonly appended to profile/page titles that are not part of a name.
_TITLE_NOISE = re.compile(
    r"\s*[\|\-–—:·•]\s*(linkedin|instagram|facebook|twitter|x|youtube|threads"
    r"|profile|professional profile|\(@[^)]*\)|home|official).*$",
    re.IGNORECASE,
)
_HANDLE_IN_PARENS = re.compile(r"\(@([a-zA-Z0-9_.]+)\)")
_NON_NAME = re.compile(r"[^a-zA-ZÀ-ɏ'’.\- ]")


def normalize_name(raw: str | None) -> str:
    """Produce a clean display name from a noisy page title / snippet."""
    if not raw:
        return ""
    # Drop a parenthesized handle like "(@jane)" before other cleanup.
    name = _HANDLE_IN_PARENS.sub("", raw)
    name = _TITLE_NOISE.sub("", name).strip()
    name = name.strip(" -–—|:·•")
    # Collapse whitespace.
    name = re.sub(r"\s+", " ", name).strip()
    return name


def name_key(name: str | None) -> str:
    """A fold-case, accent-stripped, punctuation-free key for matching names."""
    if not name:
        return ""
    # Strip accents.
    decomposed = unicodedata.normalize("NFKD", name)
    ascii_name = "".join(c for c in decomposed if not unicodedata.combining(c))
    ascii_name = _NON_NAME.sub("", ascii_name)
    return re.sub(r"\s+", " ", ascii_name).strip().lower()


def extract_handle(url: str) -> str | None:
    """Best-effort extraction of a platform username/handle from a profile URL.

    e.g. https://www.linkedin.com/in/john-smith/  -> "john-smith"
         https://instagram.com/johnsmith          -> "johnsmith"
         https://x.com/johnsmith                   -> "johnsmith"
    """
    try:
        path = urlparse(url).path.strip("/")
    except Exception:
        return None
    if not path:
        return None
    parts = [p for p in path.split("/") if p]
    if not parts:
        return None

    # LinkedIn personal profiles: /in/<handle>
    if parts[0] in {"in", "pub"} and len(parts) >= 2:
        return parts[1].lower()
    # YouTube: /@handle or /channel/<id> or /c/<name> or /user/<name>
    if parts[0].startswith("@"):
        return parts[0].lstrip("@").lower()
    if parts[0] in {"channel", "c", "user"} and len(parts) >= 2:
        return parts[1].lower()
    # Default: first path segment is usually the handle.
    return parts[0].lstrip("@").lower()


def normalize_whatsapp_url(url: str | None) -> str:
    """Collapse the same WhatsApp contact to one canonical link.

    wa.me and chat.whatsapp.com carry the identity in the path, so query params
    such as ?lang=xx are display variants and are dropped. api.whatsapp.com
    keeps its phone number, which lives in the query, so only that is kept.
    """
    if not url:
        return ""
    url = url.strip().strip("\"'")
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    host = parts.netloc.lower()
    path = parts.path.rstrip("/")
    if host == "api.whatsapp.com":
        phone = [(k, v) for k, v in parse_qsl(parts.query) if k == "phone"]
        return urlunsplit((parts.scheme, parts.netloc, path, urlencode(phone), ""))
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def clean_whitespace(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()
