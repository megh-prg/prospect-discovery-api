"""Merge duplicate profiles into one prospect.

Groups profiles that look like the same person or business using the normalized
name plus a shared handle, while trying not to merge two different people who
share a name.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

from app.platforms.base import RawProfile
from app.schemas import Platform
from app.utils.normalizers import name_key

# Generic handles that must never be used as a merge signal.
_GENERIC_HANDLES = {
    "home", "about", "profile", "user", "admin", "contact", "official",
    "page", "index", "login",
}


@dataclass
class ConsolidatedProspect:
    """A single person/business after consolidation."""

    name: str
    members: list[RawProfile] = field(default_factory=list)
    location_hint: str = ""

    def identity_text(self) -> str:
        return " ".join(m.identity_text() for m in self.members)

    def links(self) -> list[tuple[Platform, str]]:
        seen: set[tuple[Platform, str]] = set()
        out: list[tuple[Platform, str]] = []
        for m in self.members:
            key = (m.platform, m.url)
            if key not in seen:
                seen.add(key)
                out.append(key)
        return out


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def _is_mergeable_name(nk: str) -> bool:
    # Require at least a first + last name to merge by name (avoids collapsing
    # every single-word handle-derived "name" together).
    return len(nk.split()) >= 2


def _handle_signal(p: RawProfile) -> str | None:
    if not p.handle:
        return None
    h = p.handle.lower()
    if len(h) < 4 or h in _GENERIC_HANDLES:
        return None
    return h


def consolidate(profiles: list[RawProfile]) -> list[ConsolidatedProspect]:
    """Merge duplicate profiles into consolidated prospects."""
    n = len(profiles)
    if n == 0:
        return []

    uf = _UnionFind(n)
    name_index: dict[str, list[int]] = {}
    handle_index: dict[str, list[int]] = {}

    for i, p in enumerate(profiles):
        nk = name_key(p.name)
        if _is_mergeable_name(nk):
            name_index.setdefault(nk, []).append(i)
        hs = _handle_signal(p)
        if hs:
            handle_index.setdefault(hs, []).append(i)

    # Merge profiles that share a full name.
    for idxs in name_index.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)
    # Merge profiles that share a distinctive handle across platforms.
    for idxs in handle_index.values():
        for j in idxs[1:]:
            uf.union(idxs[0], j)

    groups: dict[int, list[RawProfile]] = {}
    for i, p in enumerate(profiles):
        groups.setdefault(uf.find(i), []).append(p)

    prospects: list[ConsolidatedProspect] = []
    for members in groups.values():
        prospects.append(
            ConsolidatedProspect(
                name=_best_name(members),
                members=members,
                location_hint=next(
                    (m.location_hint for m in members if m.location_hint), ""
                ),
            )
        )
    return prospects


def _best_name(members: list[RawProfile]) -> str:
    """Pick the most representative display name among merged profiles."""
    # Prefer the most common multi-word name; fall back to the longest name.
    multiword = [m.name for m in members if len(name_key(m.name).split()) >= 2]
    pool = multiword or [m.name for m in members if m.name]
    if not pool:
        return members[0].name
    counts = Counter(pool)
    best = max(counts.items(), key=lambda kv: (kv[1], len(kv[0])))
    return best[0]
