"""Score how well each prospect matches, and filter the weak ones out.

Scoring runs on the public text found for each prospect: location, interest or
keywords, and audience. No API cost, and a prospect is never confirmed on name
alone. If USE_LLM_RELEVANCE is on and a key is set, one batched LLM pass refines
borderline scores; if it fails the deterministic scores are kept.
"""
from __future__ import annotations

import logging
import re

from app.schemas import QueryUnderstanding
from app.services.deduplication_service import ConsolidatedProspect
from app.services.llm_service import LLMError, LLMService

logger = logging.getLogger(__name__)

# Keep prospects at or above this deterministic score before optional LLM pass.
MIN_SCORE = 0.2


def _tokens(text: str | None) -> list[str]:
    if not text:
        return []
    return [t for t in re.findall(r"[a-zA-Z]{3,}", text.lower())]


def _contains(haystack: str, needle: str) -> bool:
    return re.search(rf"\b{re.escape(needle.lower())}\b", haystack) is not None


class RelevanceService:
    def __init__(self, llm: LLMService, use_llm: bool):
        self.llm = llm
        self.use_llm = use_llm

    def score_deterministic(
        self, prospect: ConsolidatedProspect, u: QueryUnderstanding
    ) -> tuple[float, str]:
        text = prospect.identity_text().lower()
        score = 0.1  # base: was discovered by an authorized source
        reasons: list[str] = []

        # Location relevance (weight 0.4)
        loc_tokens = _tokens(u.location.as_text())
        if loc_tokens:
            matched = [t for t in set(loc_tokens) if _contains(text, t)]
            if matched:
                score += 0.4 * min(1.0, len(matched) / len(set(loc_tokens)))
                reasons.append(f"location match: {', '.join(sorted(matched))}")

        # Interest relevance (weight 0.35)
        if u.interest and _contains(text, u.interest):
            score += 0.35
            reasons.append(f"interest match: {u.interest}")
        elif u.keywords:
            kmatch = [k for k in u.keywords if k and _contains(text, k)]
            if kmatch:
                score += 0.35 * min(1.0, len(kmatch) / len(u.keywords))
                reasons.append(f"keyword match: {', '.join(kmatch)}")

        # Audience relevance (weight 0.15)
        aud_tokens = [t for t in _tokens(u.audience) if t not in _tokens(u.interest)]
        if aud_tokens:
            amatch = [t for t in set(aud_tokens) if _contains(text, t)]
            if amatch:
                score += 0.15 * min(1.0, len(amatch) / len(set(aud_tokens)))
                reasons.append(f"audience match: {', '.join(sorted(amatch))}")

        score = round(min(score, 1.0), 3)
        reason = "; ".join(reasons) if reasons else "discovered via authorized search"
        return score, reason

    async def evaluate(
        self, prospects: list[ConsolidatedProspect], u: QueryUnderstanding
    ) -> list[tuple[ConsolidatedProspect, float, str]]:
        scored = []
        for p in prospects:
            s, reason = self.score_deterministic(p, u)
            scored.append((p, s, reason))

        # Optional LLM refinement for prospects with at least some signal.
        if self.use_llm and self.llm.enabled:
            try:
                scored = await self._llm_refine(scored, u)
            except LLMError as exc:
                logger.warning("LLM relevance refinement skipped: %s", exc)

        scored.sort(key=lambda t: t[1], reverse=True)
        return [t for t in scored if t[1] >= MIN_SCORE]

    async def _llm_refine(self, scored, u: QueryUnderstanding):
        # Only ask the model about prospects that already have a public-text
        # signal, to keep token usage (and cost) down.
        candidates = [(i, p) for i, (p, s, _) in enumerate(scored) if s > MIN_SCORE / 2]
        if not candidates:
            return scored

        items = [
            {
                "id": i,
                "name": p.name,
                "evidence": p.identity_text()[:400],
            }
            for i, p in candidates[:20]
        ]
        system = (
            "You rate how relevant each discovered prospect is to a search "
            "query, using ONLY the provided public evidence. Return JSON: "
            '{"scores":[{"id":int,"score":float 0-1,"reason":string}]}. '
            "Do not confirm relevance on name alone; require interest and/or "
            "location evidence."
        )
        user = (
            f"Query interest: {u.interest}\nAudience: {u.audience}\n"
            f"Location: {u.location.as_text()}\nProspects: {items}"
        )
        data = await self.llm.generate_json(system, user)
        adjustments = {
            int(s["id"]): (float(s.get("score", 0)), str(s.get("reason", "")))
            for s in data.get("scores", [])
            if "id" in s
        }
        refined = []
        for i, (p, det_score, det_reason) in enumerate(scored):
            if i in adjustments:
                llm_score, llm_reason = adjustments[i]
                # Blend deterministic + LLM (equal weight) for the final score.
                blended = round((det_score + max(0.0, min(1.0, llm_score))) / 2, 3)
                reason = llm_reason or det_reason
                refined.append((p, blended, reason))
            else:
                refined.append((p, det_score, det_reason))
        return refined
