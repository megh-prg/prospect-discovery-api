"""X (formerly Twitter) public user profiles."""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform

# Reserved X/Twitter paths that are not user profiles.
_NON_PROFILE = {
    "", "home", "search", "explore", "i", "hashtag", "intent", "settings",
    "messages", "notifications", "login", "share", "privacy", "tos", "about",
}


class XPlatform(BasePlatform):
    platform = Platform.X
    domains = ("x.com", "twitter.com")
    integration_note = (
        "Discovered via web search scoped to x.com / twitter.com public "
        "profiles. Posts and reserved paths are filtered out; only /<handle> "
        "profile URLs are kept."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in self.domains):
            return False
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 1:  # /<handle> only; /<handle>/status/... are posts
            return False
        return parts[0].lower() not in _NON_PROFILE
