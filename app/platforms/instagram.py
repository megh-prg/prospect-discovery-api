"""Instagram public profiles."""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform

_NON_PROFILE = {
    "", "p", "reel", "reels", "explore", "accounts", "about", "developer",
    "directory", "stories", "tv",
}


class InstagramPlatform(BasePlatform):
    platform = Platform.INSTAGRAM
    domains = ("instagram.com",)
    integration_note = (
        "Discovered via web search scoped to instagram.com public profiles. "
        "Post (/p/), reel and system paths are filtered out. Instagram's Graph "
        "API only covers owned/business accounts, so public search is used."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not (host == "instagram.com" or host.endswith(".instagram.com")):
            return False
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 1:
            return False
        return parts[0].lower() not in _NON_PROFILE
