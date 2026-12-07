# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Feed ranking and explanations (APP_BLUEPRINT.md §12.2).

top-200 candidates by two-tower inner product (pgvector, hard filters applied in SQL)
→ LinUCB context (18-d, incl. quality q̃ and the crowd feature) → UCB + β·q̃ → MMR + run/Anywhere/AI caps
→ top 50 cached per user + filters for 5 min, served 10 per page. Every ranked list is stored in
`recommendations` with each item's context x, so events can update the bandit and /explain stays faithful.
If ranking fails, the feed falls back to quality_blend order (§9.7) and counts fallback_total."""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import numpy as np
from sidequest_ml.recsys.bandit import Candidate, LinUCB, crowd_score, rerank
from sidequest_ml.serving.features import Towers, user_static
from sidequest_ml.taxonomy import CATEGORIES

from .config import Settings
from .core.metrics import FALLBACK_TOTAL
from .core.store import Store
from .repo import Filters, Repo

log = logging.getLogger("api.ranking")
TZ = ZoneInfo("America/New_York")  # Durham
GROUP_LABEL = {0: "food and drink", 1: "outdoor and active", 2: "art and photo", 3: "history", 4: "music and nightlife",
               5: "books and thrifting", 6: "games and hidden gems", 7: "campus life"}
CARD_FIELDS = ("id", "serial_no", "title", "hook", "anywhere", "place_id", "place_name", "est_minutes", "price_tier",
               "setting", "group_size", "source", "xp", "avg_rating", "log_count", "category", "cover_photo_id")


def local_time(now: datetime | None = None) -> tuple[float, bool]:
    t = (now or datetime.now(TZ)).astimezone(TZ)
    return t.hour + t.minute / 60, t.weekday() >= 5


def card(row: dict) -> dict:
    out = {k: row.get(k) for k in CARD_FIELDS}
    d = row.get("dist_mi")
    out["distance_mi"] = None if d is None else round(float(d), 2)
    return out


# ---------------------------------------------------------------- explanations
def contributions(theta: np.ndarray, x: np.ndarray) -> np.ndarray:
    return theta * x


def reasons(theta: np.ndarray, x: np.ndarray, quest: dict, interests: list[str] | None = None,
            nearest_done: str | None = None, limit: int = 3) -> list[dict]:
    """Templates for the positive terms θᵢ·xᵢ, strongest first, plus interest overlap and the closest quest the
    user completed. Ratings are cited only when people's ratings drive quality (≥ 3 logs), never the judge."""
    c = contributions(theta, x)
    out: list[tuple[float, dict]] = []
    if c[0] > 0:
        out.append((c[0], {"kind": "taste", "text": "Matches what you're into"}))
    if c[1] > 0 and (quest.get("log_count") or 0) >= 3 and quest.get("avg_rating"):
        out.append((c[1], {"kind": "rating",
                           "text": f"Rated {quest['avg_rating']:.1f} by {quest['log_count']} people"}))
    g = int(np.argmax(x[2:10]))
    if c[2 + g] > 0:
        out.append((c[2 + g], {"kind": "category", "text": f"You tend to go for {GROUP_LABEL[g]} quests"}))
    if c[16] > 0:
        out.append((c[16], {"kind": "time", "text": "A good fit for the weekend"}))
    if c[14] + c[15] > 0:
        out.append((c[14] + c[15], {"kind": "time", "text": "Fits this time of day"}))
    if c[17] > 0:
        out.append((c[17], {"kind": "crowd", "text": "People on Sidequest have been going for this one"}))
    out.sort(key=lambda t: -t[0])
    items = [r for _, r in out]
    if interests and quest.get("category") in interests:
        items.insert(0, {"kind": "interest", "text": f"You picked {CATEGORIES[quest['category']]}"})
    if nearest_done:
        items.append({"kind": "similar", "text": f"Because you did “{nearest_done}”"})
    return items[:limit]


# ---------------------------------------------------------------- ranker
class Ranker:
    def __init__(self, repo: Repo, store: Store, towers: Towers, s: Settings):
        self.repo, self.store, self.towers, self.s = repo, store, towers, s

    # -- cache keys: a per-user version number makes invalidation one INCR, with any store
    def _version(self, user_id: str) -> int:
        return int(self.store.get(f"fv:{user_id}") or 0)

    def invalidate(self, user_id: str) -> None:
        self.store.incr(f"fv:{user_id}", 86400)

    def bandit(self, user_id: str) -> LinUCB:
        row = self.repo.get_bandit(user_id)
        if row:
            return LinUCB.from_json(row, alpha=self.s.bandit_alpha)
        return LinUCB(alpha=self.s.bandit_alpha, prior_crowd=self.s.crowd_prior)

    def user_vector(self, user_id: str, prefs: dict | None) -> np.ndarray:
        prefs = prefs or {}
        hist_text, hist_item = self.repo.history(user_id)
        static = user_static(prefs.get("interests") or [], prefs.get("price_pref"))
        return self.towers.user_vector(static, hist_text, hist_item)

    def crowd(self) -> dict[str, float]:
        cached = self.store.get("crowd:v1")
        if cached is not None:
            return cached
        counts = self.repo.crowd_counts()
        acc = sum(a for a, _ in counts.values())
        imp = sum(i for _, i in counts.values())
        g = acc / imp if imp else 0.0
        out = {q: crowd_score(a, i, g) for q, (a, i) in counts.items()}
        self.store.set("crowd:v1", out, self.s.crowd_cache_ttl_s)
        return out

    def _origin(self, prefs: dict | None, lat: float | None, lng: float | None) -> tuple[float, float] | None:
        if lat is not None and lng is not None:
            return (lat, lng)
        if prefs and prefs.get("lat") is not None:
            return (prefs["lat"], prefs["lng"])
        return None

    def _rank(self, user_id: str, f: Filters, origin, prefs: dict | None, now: datetime | None) -> dict:
        exclude = self.repo.excluded_quest_ids(user_id)
        uvec = self.user_vector(user_id, prefs)
        rows = self.repo.candidates(uvec, f, origin, exclude, self.s.candidate_pool)
        if not rows:
            return {"rec_id": None, "items": [], "model_version": self.s.model_version}
        crowd = self.crowd()
        cands = []
        for r in rows:
            iv = np.asarray(r["item_vector"], np.float32) if r.get("item_vector") else None
            cands.append(Candidate(
                quest_id=r["id"], tt_score=float(iv @ uvec) if iv is not None else 0.0,
                category=r.get("category") or "hidden_gems", price_tier=r.get("price_tier"),
                est_minutes=r.get("est_minutes"), distance_mi=r.get("dist_mi"), quality_blend=r.get("quality_blend"),
                anywhere=bool(r.get("anywhere")), ai=r.get("source") == "ai", place_id=r.get("place_id"),
                item_vec=iv, crowd=crowd.get(r["id"], 0.0)))
        hour, weekend = local_time(now)
        bandit = self.bandit(user_id)
        theta = np.linalg.solve(bandit.A, bandit.b)
        ranked = rerank(cands, bandit, hour, weekend, k=self.s.ranked_list_size, beta=self.s.quality_beta)
        by_id = {r["id"]: r for r in rows}
        interests = (prefs or {}).get("interests") or []
        items, rec_items = [], []
        for pos, (c, x, score) in enumerate(ranked):
            row = by_id[c.quest_id]
            why = reasons(theta, x, row, interests, limit=1)
            items.append(card(row) | {"position": pos, "reason": why[0]["text"] if why else None})
            rec_items.append({"quest_id": c.quest_id, "position": pos, "score": round(score, 5),
                              "x": [round(float(v), 5) for v in x]})
        rec_id = self.repo.save_recommendation(user_id, self.s.model_version, rec_items)
        return {"rec_id": rec_id, "items": items, "model_version": self.s.model_version}

    def _fallback(self, user_id: str, f: Filters, origin) -> dict:
        FALLBACK_TOTAL.labels("feed").inc()
        rows = self.repo.fallback_quests(f, origin, self.repo.excluded_quest_ids(user_id), self.s.ranked_list_size)
        return {"rec_id": None, "model_version": "fallback-quality",
                "items": [card(r) | {"position": i, "reason": None} for i, r in enumerate(rows)]}

    def feed(self, user_id: str, f: Filters, lat: float | None = None, lng: float | None = None,
             cursor: int = 0, now: datetime | None = None) -> dict:
        prefs = self.repo.get_prefs(user_id)
        origin = self._origin(prefs, lat, lng)
        okey = "none" if origin is None else f"{origin[0]:.3f},{origin[1]:.3f}"  # ~100 m: nearby reloads share a cache
        key = "feed:" + hashlib.sha1(f"{user_id}|{self._version(user_id)}|{f.key()}|{okey}".encode()).hexdigest()
        cached = self.store.get(key)
        hit = cached is not None
        if not hit:
            try:
                cached = self._rank(user_id, f, origin, prefs, now)
            except Exception:
                log.exception("ranking failed; serving quality fallback")
                cached = self._fallback(user_id, f, origin)
            self.store.set(key, cached, self.s.feed_cache_ttl_s)
        page = cached["items"][cursor:cursor + self.s.page_size]
        nxt = cursor + self.s.page_size
        return {"rec_id": cached["rec_id"], "model_version": cached["model_version"], "items": page,
                "next_cursor": nxt if nxt < len(cached["items"]) else None, "cached": hit}
