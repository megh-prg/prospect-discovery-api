"""Pull public contact info from a prospect's own pages.

Fetches the website or landing page found via Google and extracts public email
addresses, phone numbers and WhatsApp links. Every fetch goes through the SSRF
check. Only pages that are already public are read, nothing is guessed, and no
private profiles are touched.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

import httpx
from bs4 import BeautifulSoup

from app.config import Settings
from app.utils.normalizers import normalize_whatsapp_url
from app.utils.validators import extract_emails, extract_phones, is_safe_public_url

logger = logging.getLogger(__name__)

# Stop at HTML delimiters (quotes, angle brackets) so a link scanned out of raw
# markup doesn't pick up the closing attribute quote.
_WA_RE = re.compile(
    r"https?://(?:wa\.me|api\.whatsapp\.com/send|chat\.whatsapp\.com)/[^\s\"'<>)]+",
    re.IGNORECASE,
)


@dataclass
class Contacts:
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    whatsapp: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return not (self.emails or self.phones or self.whatsapp)


class ContactExtractor:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.settings = settings
        self.client = client
        self._budget = settings.max_contact_fetches

    async def extract(self, url: str, region: str | None = None) -> Contacts:
        """Fetch one public page and extract contact info. Safe on all errors."""
        contacts = Contacts()
        if not self.settings.enable_contact_extraction:
            return contacts
        if self._budget <= 0:
            return contacts
        if not is_safe_public_url(url):  # SSRF / private-network guard
            logger.debug("skip unsafe url for contact extraction: %s", url)
            return contacts

        self._budget -= 1
        try:
            resp = await self.client.get(
                url,
                timeout=self.settings.http_timeout,
                follow_redirects=True,
                headers={"User-Agent": "prospect-discovery/1.0 (+contact-extract)"},
            )
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.debug("contact fetch failed for %s: %s", url, exc)
            return contacts

        ctype = resp.headers.get("content-type", "")
        if "html" not in ctype and "text" not in ctype:
            return contacts

        html = resp.text
        soup = BeautifulSoup(html, "html.parser")

        # Prefer explicit mailto:/tel: anchors (highest confidence).
        for a in soup.find_all("a", href=True):
            href = a["href"].strip()
            low = href.lower()
            if low.startswith("mailto:"):
                for e in extract_emails(href[7:]):
                    _add(contacts.emails, e)
            elif low.startswith("tel:"):
                for p in extract_phones(href[4:], region):
                    _add(contacts.phones, p)
            elif _WA_RE.match(href):
                _add(contacts.whatsapp, normalize_whatsapp_url(href))

        # Then scan visible text for additional public emails / phones / wa links.
        text = soup.get_text(" ", strip=True)
        for e in extract_emails(text):
            _add(contacts.emails, e)
        for p in extract_phones(text, region):
            _add(contacts.phones, p)
        for m in _WA_RE.findall(html):
            _add(contacts.whatsapp, normalize_whatsapp_url(m))

        return contacts


def _add(seq: list[str], value: str, limit: int = 3) -> None:
    if value and value not in seq and len(seq) < limit:
        seq.append(value)
