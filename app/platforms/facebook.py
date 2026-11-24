"""Facebook public profiles and pages."""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform

_NON_PROFILE = {
    "", "watch", "marketplace", "groups", "events", "login", "help", "policies",
    "sharer", "dialog", "search", "pages", "photo", "story.php", "home.php",
}


class FacebookPlatform(BasePlatform):
    platform = Platform.FACEBOOK
    domains = ("facebook.com", "fb.com")
    integration_note = (
        "Discovered via web search scoped to facebook.com public profiles and "
        "pages (/<username>, /people/, profile.php?id=). System/utility paths "
        "are excluded."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in self.domains):
            return False
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            return False
        first = parts[0].lower()
        if first in {"profile.php", "people"}:
            return True
        if first in _NON_PROFILE:
            return False
        # A single-segment vanity username, e.g. /nike
        return len(parts) == 1
