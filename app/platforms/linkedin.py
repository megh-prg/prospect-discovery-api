"""LinkedIn public professional profiles.

LinkedIn offers no open public profile-search API and prohibits scraping, so
discovery is done via authorized web search scoped to `linkedin.com/in/...`
public profile URLs. Only public profile pages indexed by the search engine
are surfaced; we never log in or access gated content.
"""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform


class LinkedInPlatform(BasePlatform):
    platform = Platform.LINKEDIN
    domains = ("linkedin.com",)
    integration_note = (
        "Discovered via Google Programmable Search scoped to linkedin.com/in "
        "public profiles. No LinkedIn API or scraping is used (ToS-compliant)."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not (host == "linkedin.com" or host.endswith(".linkedin.com")):
            return False
        # Personal profiles live under /in/; company pages under /company/.
        path = parsed.path.lower()
        return path.startswith("/in/") or path.startswith("/pub/")
