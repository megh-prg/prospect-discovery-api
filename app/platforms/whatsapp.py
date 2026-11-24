"""WhatsApp publicly available contact / click-to-chat links.

WhatsApp has no profile network to search. Businesses and creators publish
public "click to chat" links (wa.me/<number>, api.whatsapp.com/send?phone=...,
or chat.whatsapp.com/<invite> for public groups). We discover those public
links via authorized web search. We never message anyone or join groups.
"""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform, QueryUnderstanding
from app.utils.normalizers import clean_whitespace


class WhatsAppPlatform(BasePlatform):
    platform = Platform.WHATSAPP
    domains = ("wa.me", "api.whatsapp.com", "chat.whatsapp.com", "whatsapp.com")
    integration_note = (
        "Public WhatsApp click-to-chat links (wa.me / chat.whatsapp.com) are "
        "discovered via web search. No messages are sent and no groups joined; "
        "only links the owner published publicly are surfaced."
    )

    def build_queries(self, u: QueryUnderstanding) -> list[str]:
        terms = self._query_terms(u)
        return [
            f"(site:wa.me OR site:chat.whatsapp.com OR site:api.whatsapp.com) {terms}".strip(),
            # Also catch pages that embed a wa.me link in their text.
            f'{terms} "wa.me"'.strip(),
        ]

    def is_profile_url(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        return any(host == d or host.endswith("." + d) for d in self.domains)
