"""Google discovery source.

Google is a *discovery* source, not a destination platform. Per the spec, the
final prospect records must contain relevant individual/business profiles, not
generic search-result URLs. So this module runs a general (non-site-scoped)
web search and keeps results that look like a person's or business's own
website or landing page -- excluding the social networks (handled by their own
modules) and common aggregator/noise domains. Kept results are surfaced as a
`Website` link on the prospect.
"""
from __future__ import annotations

from urllib.parse import urlparse

from app.platforms.base import BasePlatform
from app.schemas import Platform, QueryUnderstanding

# Domains handled by dedicated platform modules or that are not a prospect's
# own site (directories, marketplaces, encyclopaedias, etc.).
_EXCLUDED = {
    "linkedin.com", "instagram.com", "facebook.com", "fb.com", "twitter.com",
    "x.com", "youtube.com", "youtu.be", "threads.net", "threads.com", "wa.me",
    "whatsapp.com", "api.whatsapp.com", "chat.whatsapp.com", "tiktok.com",
    "pinterest.com", "reddit.com", "quora.com", "wikipedia.org", "google.com",
    "yelp.com", "tripadvisor.com", "crunchbase.com", "bloomberg.com",
    "glassdoor.com", "indeed.com", "amazon.com", "medium.com", "github.com",
}


class GooglePlatform(BasePlatform):
    platform = Platform.WEBSITE
    domains = ()  # no site filter: general web discovery
    integration_note = (
        "General Google Programmable Search discovery. Social-network and "
        "directory/aggregator domains are filtered out so only a prospect's "
        "own website/landing page is kept (surfaced as a Website link), per "
        "the rule that Google results must resolve to real profiles, not "
        "generic search URLs."
    )

    def build_queries(self, u: QueryUnderstanding) -> list[str]:
        return [self._query_terms(u)]

    def is_profile_url(self, url: str) -> bool:
        host = (urlparse(url).hostname or "").lower()
        if not host:
            return False
        host = host[4:] if host.startswith("www.") else host
        return not any(host == d or host.endswith("." + d) for d in _EXCLUDED)
