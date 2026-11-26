"""Unit + API tests for the prospect discovery service.

These tests run fully offline (no API keys, no network): they exercise
validation, normalization, platform URL filtering, deduplication, query
fallback parsing, relevance scoring, and the API contract in the
"not configured" path (which must return zero fabricated prospects).
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.platforms.base import RawProfile
from app.platforms.instagram import InstagramPlatform
from app.platforms.linkedin import LinkedInPlatform
from app.platforms.x_platform import XPlatform
from app.platforms.youtube import YouTubePlatform
from app.schemas import Location, Platform, QueryUnderstanding
from app.services.deduplication_service import consolidate
from app.services.llm_service import LLMService, _extract_json
from app.services.query_service import QueryService
from app.services.relevance_service import RelevanceService
from app.utils import normalizers, validators


# --------------------------------------------------------------------------- #
# Validators
# --------------------------------------------------------------------------- #
def test_email_validation():
    assert validators.is_valid_email("jane.doe@acme.co")
    assert not validators.is_valid_email("not-an-email")
    assert not validators.is_valid_email("test@example.com")  # noise domain
    emails = validators.extract_emails("Reach me at Jane@Acme.CO or junk@@x")
    assert "jane@acme.co" in emails


def test_phone_validation():
    phones = validators.extract_phones("Call +1 202-555-0143 today", "US")
    assert phones == ["+12025550143"]
    assert validators.extract_phones("123", "US") == []


def test_ssrf_guard_blocks_private_and_local():
    assert not validators.is_safe_public_url("http://localhost/admin")
    assert not validators.is_safe_public_url("http://127.0.0.1:8000")
    assert not validators.is_safe_public_url("http://192.168.1.5/")
    assert not validators.is_safe_public_url("http://169.254.169.254/latest")
    assert not validators.is_safe_public_url("ftp://example.com/file")
    assert not validators.is_safe_public_url("http://10.0.0.1/")


# --------------------------------------------------------------------------- #
# Normalizers
# --------------------------------------------------------------------------- #
def test_normalize_name_strips_platform_noise():
    assert normalizers.normalize_name("John Smith | LinkedIn") == "John Smith"
    assert normalizers.normalize_name("Jane Doe (@jane) • Instagram") == "Jane Doe"


def test_name_key_folds_accents_and_case():
    assert normalizers.name_key("José  Ñúñez") == "jose nunez"


def test_extract_handle():
    assert normalizers.extract_handle("https://linkedin.com/in/john-smith/") == "john-smith"
    assert normalizers.extract_handle("https://x.com/janedoe") == "janedoe"
    assert normalizers.extract_handle("https://youtube.com/@creator") == "creator"


def test_link_dedup_key_collapses_case_and_tracking_params():
    k = normalizers.link_dedup_key
    # Same profile, different case + a ?lang= variant -> one key.
    assert k("https://x.com/WSHFreedom") == k("https://x.com/wshfreedom?lang=ms")
    # Trailing slash and tracking params don't matter.
    assert k("https://insta.com/a/") == k("https://insta.com/a?igshid=xyz")
    # A functional param (not in the noise list) is kept, so these differ.
    assert k("https://facebook.com/profile.php?id=1") != k("https://facebook.com/profile.php?id=2")


def test_normalize_whatsapp_url_drops_lang_variant():
    n = normalizers.normalize_whatsapp_url
    assert n("https://wa.me/shop?lang=af") == "https://wa.me/shop"
    assert n('https://wa.me/shop"') == "https://wa.me/shop"


# --------------------------------------------------------------------------- #
# Platform URL filtering
# --------------------------------------------------------------------------- #
def test_platform_profile_url_filters():
    assert LinkedInPlatform(None).is_profile_url("https://www.linkedin.com/in/jane/")
    assert not LinkedInPlatform(None).is_profile_url("https://www.linkedin.com/feed/")

    assert XPlatform(None).is_profile_url("https://x.com/janedoe")
    assert not XPlatform(None).is_profile_url("https://x.com/janedoe/status/123")
    assert not XPlatform(None).is_profile_url("https://x.com/search?q=x")

    assert InstagramPlatform(None).is_profile_url("https://instagram.com/janedoe")
    assert not InstagramPlatform(None).is_profile_url("https://instagram.com/p/abc/")

    assert YouTubePlatform(None).is_profile_url("https://youtube.com/@creator")
    assert not YouTubePlatform(None).is_profile_url("https://youtube.com/watch?v=x")


# --------------------------------------------------------------------------- #
# Deduplication / consolidation
# --------------------------------------------------------------------------- #
def test_consolidation_merges_same_person_across_platforms():
    profiles = [
        RawProfile("Jane Doe", Platform.LINKEDIN, "https://linkedin.com/in/janedoe", handle="janedoe"),
        RawProfile("Jane Doe", Platform.INSTAGRAM, "https://instagram.com/janedoe", handle="janedoe"),
        RawProfile("Bob Lee", Platform.X, "https://x.com/boblee", handle="boblee"),
    ]
    result = consolidate(profiles)
    names = sorted(p.name for p in result)
    assert names == ["Bob Lee", "Jane Doe"]
    jane = next(p for p in result if p.name == "Jane Doe")
    assert len(jane.links()) == 2


def test_consolidation_does_not_merge_distinct_single_names():
    profiles = [
        RawProfile("football", Platform.INSTAGRAM, "https://instagram.com/football1", handle="football1"),
        RawProfile("football", Platform.INSTAGRAM, "https://instagram.com/football2", handle="football2"),
    ]
    # Single-word "names" must not collapse into one prospect.
    assert len(consolidate(profiles)) == 2


# --------------------------------------------------------------------------- #
# Query understanding fallback (no LLM)
# --------------------------------------------------------------------------- #
def test_query_fallback_parser():
    llm = LLMService(Settings(gemini_api_key=""), client=None)
    svc = QueryService(llm)
    understanding, used = asyncio.run(svc.understand("Restaurant owners in Dubai UAE"))
    assert used is False
    assert understanding.location.country == "United Arab Emirates"
    assert understanding.target_type.value == "business"
    assert "Dubai" in (understanding.location.city or "")


# --------------------------------------------------------------------------- #
# Relevance scoring
# --------------------------------------------------------------------------- #
def test_relevance_scoring_rewards_evidence():
    from app.services.deduplication_service import ConsolidatedProspect

    u = QueryUnderstanding(
        interest="Football",
        audience="Football lovers",
        location=Location(city="Washington DC", country="United States"),
        keywords=["football"],
    )
    svc = RelevanceService(LLMService(Settings(), client=None), use_llm=False)

    strong = ConsolidatedProspect(
        name="John Smith",
        members=[RawProfile("John Smith", Platform.X, "https://x.com/js",
                            extra_text="Football fan in Washington DC, USA")],
    )
    weak = ConsolidatedProspect(
        name="Jane Roe",
        members=[RawProfile("Jane Roe", Platform.X, "https://x.com/jr",
                            extra_text="Cooking blogger in Paris")],
    )
    s_strong, _ = svc.score_deterministic(strong, u)
    s_weak, _ = svc.score_deterministic(weak, u)
    assert s_strong > s_weak
    assert s_strong >= 0.5


# --------------------------------------------------------------------------- #
# LLM JSON extraction helper
# --------------------------------------------------------------------------- #
def test_extract_json_handles_fences():
    assert _extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json('Here you go: {"b": 2} thanks') == {"b": 2}


# --------------------------------------------------------------------------- #
# API contract
# --------------------------------------------------------------------------- #
@pytest.fixture
def client():
    # Use TestClient as a context manager so the app lifespan (which creates
    # the shared httpx client) actually runs.
    with TestClient(app) as c:
        yield c


def test_root_and_health(client):
    assert client.get("/health").json()["status"] == "ok"
    assert client.get("/").json()["endpoint"] == "POST /prospect-discovery"


def test_empty_query_rejected(client):
    resp = client.post("/prospect-discovery", json={"query": "  "})
    assert resp.status_code == 422


def test_discovery_without_keys_returns_no_fabricated_prospects(client, monkeypatch):
    # With no search provider configured, the API must succeed but return an
    # empty prospect list and a clear warning -- never invented prospects.
    # Force an unconfigured Settings so the test does not depend on a local
    # .env that may have real keys.
    import app.main as main_mod

    unconfigured = Settings(
        gemini_api_key="",
        openai_api_key="",
        anthropic_api_key="",
        google_search_api_key="",
        google_search_cx="",
        serpapi_api_key="",
    )
    monkeypatch.setattr(main_mod, "get_settings", lambda: unconfigured)
    resp = client.post(
        "/prospect-discovery",
        json={"query": "Football lovers in Washington DC in USA"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["total_prospects"] == 0
    assert body["prospects"] == []
    assert any("not configured" in w.lower() for w in body["warnings"])
