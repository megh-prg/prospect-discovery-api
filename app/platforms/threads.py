"""Threads public profiles."""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform


class ThreadsPlatform(BasePlatform):
    platform = Platform.THREADS
    domains = ("threads.net", "threads.com")
    integration_note = (
        "Discovered via web search scoped to threads.net /@handle public "
        "profiles. Individual post URLs (/post/) are excluded."
    )

    def is_profile_url(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not any(host == d or host.endswith("." + d) for d in self.domains):
            return False
        parts = [p for p in parsed.path.split("/") if p]
        # Profiles are /@handle ; posts are /@handle/post/<id>
        return len(parts) == 1 and parts[0].startswith("@")
