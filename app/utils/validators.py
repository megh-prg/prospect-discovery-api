"""URL/SSRF, email and phone validation. Plain Python, no LLM calls."""
from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlparse

import phonenumbers

# --- Email --------------------------------------------------------------------
# Pragmatic RFC-5322-ish pattern. Good enough to reject obvious junk while not
# dropping real-world addresses.
_EMAIL_RE = re.compile(
    r"(?:[a-zA-Z0-9_.+-]+)@(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,}"
)

# Addresses that are almost always noise / placeholders, not a real prospect.
_EMAIL_NOISE = (
    "example.com",
    "sentry.io",
    "wix.com",
    "domain.com",
    "email.com",
    "yourdomain",
    "@2x",
)


def is_valid_email(value: str) -> bool:
    value = value.strip().lower()
    if not _EMAIL_RE.fullmatch(value):
        return False
    return not any(noise in value for noise in _EMAIL_NOISE)


def extract_emails(text: str) -> list[str]:
    """Return a de-duplicated list of plausible public emails found in text."""
    found: list[str] = []
    for match in _EMAIL_RE.findall(text or ""):
        email = match.strip().lower()
        if is_valid_email(email) and email not in found:
            found.append(email)
    return found


# --- Phone --------------------------------------------------------------------
def extract_phones(text: str, default_region: str | None = None) -> list[str]:
    """Extract and validate phone numbers using Google's libphonenumber.

    Only numbers that libphonenumber considers *valid* are returned, formatted
    in E.164. This avoids returning random digit sequences as "phone numbers".
    """
    found: list[str] = []
    try:
        for match in phonenumbers.PhoneNumberMatcher(text or "", default_region):
            if phonenumbers.is_valid_number(match.number):
                e164 = phonenumbers.format_number(
                    match.number, phonenumbers.PhoneNumberFormat.E164
                )
                if e164 not in found:
                    found.append(e164)
    except Exception:
        # libphonenumber can raise on pathological input; treat as "no phones".
        return found
    return found


# --- URL / SSRF ---------------------------------------------------------------
_ALLOWED_SCHEMES = {"http", "https"}


def is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    return parsed.scheme in _ALLOWED_SCHEMES and bool(parsed.netloc)


def _ip_is_private(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True  # unknown -> treat as unsafe
    return (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_reserved
        or addr.is_multicast
        or addr.is_unspecified
    )


def is_safe_public_url(url: str) -> bool:
    """SSRF guard: reject non-HTTP(S) URLs and hosts that resolve to private,
    loopback, link-local, or reserved IP ranges (Section 11 / internal-network
    protection).

    This is applied to every page we fetch for contact extraction.
    """
    if not is_valid_http_url(url):
        return False

    host = urlparse(url).hostname
    if not host:
        return False

    # Block obvious internal hostnames outright.
    lowered = host.lower()
    if lowered in {"localhost"} or lowered.endswith((".local", ".internal")):
        return False

    # If the host is a literal IP, check it directly.
    try:
        ipaddress.ip_address(host)
        return not _ip_is_private(host)
    except ValueError:
        pass

    # Otherwise resolve the hostname and reject if ANY resolved IP is private.
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError, OSError):
        return False

    for info in infos:
        ip = info[4][0]
        if _ip_is_private(ip):
            return False
    return True
