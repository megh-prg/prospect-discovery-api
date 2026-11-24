"""YouTube public creator / channel profiles."""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform


class YouTubePlatform(BasePlatform):
    platform = Platform.YOUTUBE
    domains = ("youtube.com",)
    integration_note = (
        "Discovered via web search scoped to youtube.com channel/handle URLs "
        "(/@handle, /channel/, /c/, /user/). Video and watch URLs are excluded."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not (host == "youtube.com" or host.endswith(".youtube.com")):
            return False
        path = parsed.path
        parts = [p for p in path.split("/") if p]
        if not parts:
            return False
        if parts[0].startswith("@"):
            return True
        return parts[0].lower() in {"channel", "c", "user"}
