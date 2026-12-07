# AI-assisted: Claude Code; reviewed/modified by Phey.
"""In-memory stand-in for PgRepo, with the same filtering semantics, for fast API tests."""
from __future__ import annotations

import itertools
import uuid

import numpy as np

from app.repo import CLOSE_MI, FAR_MI, Filters

CATS = ["food_drink", "outdoors_trails", "art_murals", "books", "history", "games_puzzles", "music_nightlife",
        "campus_life"]


def make_quests(n: int = 30, seed: int = 0) -> list[dict]:
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        v = rng.normal(size=32)
        anywhere = i % 5 == 0
        out.append({"id": str(uuid.UUID(int=i + 1)), "serial_no": 100 + i, "title": f"Quest number {i}",
                    "hook": "A small adventure close to home.", "anywhere": anywhere,
                    "place_id": None if anywhere else str(uuid.UUID(int=1000 + i)), "place_name": None if anywhere else f"Place {i}",
                    "est_minutes": [30, 90, 150, 240][i % 4], "price_tier": ["free", "budget", "splurge"][i % 3],
                    "setting": "either", "group_size": ["solo", "friends", "any"][i % 3], "source": "ai" if i % 7 == 0 else "catalog",
                    "xp": 25, "avg_rating": 4.5 if i % 4 == 0 else None, "log_count": 5 if i % 4 == 0 else 0,
                    "quality_blend": 3.0 + (i % 5) * 0.4, "category": CATS[i % len(CATS)], "cover_photo_id": None,
                    "tags": [], "item_vector": (v / np.linalg.norm(v)).tolist(), "dist_mi": None if anywhere else 0.3 * (i % 8),
                    "published_at": None})
    return out


class FakeRepo:
    def __init__(self, quests: list[dict] | None = None):
        self.quests = {q["id"]: q for q in (quests or make_quests())}
        self.prefs: dict[str, dict] = {}
        self.bandits: dict[str, dict] = {}
        self.recs: dict[str, dict] = {}
        self.events: list[dict] = []
        self.keys: set[str] = set()
        self.user_quests: dict[tuple[str, str], str] = {}
        self.admins: set[str] = set()
        self.jobs: set[tuple[str, str]] = set()
        self.fail_candidates = False
        self.places = {str(uuid.UUID(int=1000 + i)): {"id": str(uuid.UUID(int=1000 + i)), "name": f"Place {i}",
                                                      "category": CATS[i % len(CATS)], "address": None, "description": None}
                       for i in range(30)}
        self.inserted: list[dict] = []
        self._ts = itertools.count()

    def get_prefs(self, user_id):
        return self.prefs.get(user_id)

    def upsert_prefs(self, user_id, prefs):
        origin = prefs.get("origin")
        old = self.prefs.get(user_id, {})
        self.prefs[user_id] = {**prefs, "lat": origin[0] if origin else old.get("lat"),
                               "lng": origin[1] if origin else old.get("lng")}

    def history(self, user_id):
        liked = (self.prefs.get(user_id, {}).get("calibration") or {}).get("liked", [])
        ids = [q for (u, q), st in self.user_quests.items() if u == user_id and st in ("saved", "active", "completed")]
        ids += [q for q in liked if q in self.quests]
        if not ids:
            return np.zeros((0, 384), np.float32), np.zeros((0, 32), np.float32)
        return (np.full((len(ids), 384), 0.05, np.float32),
                np.array([self.quests[q]["item_vector"] for q in ids], np.float32))

    def excluded_quest_ids(self, user_id):
        return [q for (u, q), st in self.user_quests.items() if u == user_id and st in ("completed", "dismissed")]

    def _filtered(self, f: Filters, exclude):
        out = []
        for q in self.quests.values():
            if q["id"] in exclude:
                continue
            if f.price and q["price_tier"] not in f.price:
                continue
            if f.who and q["group_size"] not in {g for w in f.who for g in ({"solo": ["solo", "any"], "friends": ["friends", "any"]}[w])}:
                continue
            if f.time:
                m = q["est_minutes"]
                ok = {"lt1h": m < 60, "h1_2": 60 <= m <= 120, "h2_4": 120 < m < 240, "halfday": m >= 240}
                if not any(ok[t] for t in f.time):
                    continue
            if f.dist:
                d = q["dist_mi"]
                ok = ("anywhere" in f.dist and q["anywhere"]) or ("close" in f.dist and not q["anywhere"] and d <= CLOSE_MI) \
                    or ("far" in f.dist and not q["anywhere"] and d > FAR_MI)
                if not ok:
                    continue
            out.append(dict(q))
        return out

    def candidates(self, user_vec, f, origin, exclude, limit):
        if self.fail_candidates:
            raise RuntimeError("pgvector is down")
        rows = self._filtered(f, exclude)
        rows.sort(key=lambda q: -float(np.dot(q["item_vector"], user_vec)))
        return rows[:limit]

    def fallback_quests(self, f, origin, exclude, limit):
        rows = self._filtered(f, exclude)
        rows.sort(key=lambda q: -(q["quality_blend"] or 0))
        return rows[:limit]

    def crowd_counts(self):
        out: dict[str, list[int]] = {}
        for e in self.events:
            c = out.setdefault(e["quest_id"], [0, 0])
            c[0] += e["type"] == "accept"
            c[1] += e["type"] == "impression"
        return {k: (a, i) for k, (a, i) in out.items()}

    def get_bandit(self, user_id):
        return self.bandits.get(user_id)

    def save_bandit(self, user_id, state):
        self.bandits[user_id] = state

    def save_recommendation(self, user_id, model_version, items):
        rid = str(uuid.uuid4())
        self.recs[rid] = {"rec_id": rid, "user_id": user_id, "model_version": model_version, "items": items}
        return rid

    def get_recommendation(self, rec_id, user_id):
        r = self.recs.get(rec_id)
        return r if r and r["user_id"] == user_id else None

    def existing_quest_ids(self, ids):
        return {i for i in ids if i in self.quests}

    def insert_events(self, user_id, events):
        out = []
        for e in events:
            if e["idempotency_key"] in self.keys:
                continue
            self.keys.add(e["idempotency_key"])
            self.events.append({**e, "user_id": user_id, "ts": next(self._ts)})
            out.append(e)
        return out

    def ignored_impressions(self, user_id, quest_id):
        n = 0
        for e in reversed(self.events):
            if e["user_id"] != user_id or e["quest_id"] != quest_id:
                continue
            if e["type"] != "impression":
                break
            n += 1
        return n

    def quest_brief(self, quest_id):
        return self.quests.get(quest_id)

    def nearest_done(self, user_id, item_vector, exclude):
        done = [q for (u, q), st in self.user_quests.items() if u == user_id and st == "completed" and q != exclude]
        if not done:
            return None
        best = max(done, key=lambda q: float(np.dot(self.quests[q]["item_vector"], item_vector)))
        return self.quests[best]["title"]

    def fresh(self, days, limit):
        return [q for q in self.quests.values() if q["source"] == "ai"][:limit]

    def is_admin(self, user_id):
        return user_id in self.admins

    def enqueue_generation(self, place_ids, reason, generator_version):
        new = [(p, generator_version) for p in place_ids if (p, generator_version) not in self.jobs]
        self.jobs.update(new)
        return len(new)

    def ping(self):
        return None

    def place_brief(self, place_id):
        return self.places.get(place_id)

    def quest_for_spinoff(self, quest_id):
        q = self.quests.get(quest_id)
        return None if q is None else {"id": q["id"], "steps": q.get("steps", ["Walk in.", "Look around.", "Leave."]),
                                       "status": q.get("status", "published"), "author_id": None}

    def insert_user_quest(self, q):
        qid = str(uuid.uuid4())
        place_id = q.get("place_id")
        if q.get("new_place"):
            place_id = str(uuid.uuid4())
            self.places[place_id] = {"id": place_id, "name": q["new_place"]["name"], "category": q["category"]}
            if q["status"] == "published":
                self.jobs.add((place_id, q["generator_version"]))
        self.inserted.append(q | {"id": qid, "place_id": place_id})
        return {"id": qid, "serial_no": 9000 + len(self.inserted), "status": q["status"], "place_id": place_id}


    # admin
    def moderation_queue(self, limit):
        return [{"quest_id": q["id"], "title": q["title"], "status": q["status"], "flagged_by": "Safety check",
                 "reason": ", ".join(q["safety_layers"]["rules"]["reasons"])}
                for q in self.inserted if q["status"] == "in_review"][:limit]

    def moderate_quest(self, quest_id, status, admin_id, generator_version):
        q = next((q for q in self.inserted if q["id"] == quest_id), None)
        if q is None:
            return None
        q["status"] = status
        jobs = 0
        if status == "published" and q.get("new_place") and (q["place_id"], generator_version) not in self.jobs:
            self.jobs.add((q["place_id"], generator_version))
            jobs = 1
        return {"id": quest_id, "status": status, "author_id": q["author_id"], "place_id": q["place_id"],
                "generation_jobs_enqueued": jobs}

    def generation_runs(self, limit):
        return []


class FakeEmbedder:
    def embed(self, texts):
        out = []
        for t in texts:
            v = np.random.default_rng(abs(hash(t)) % 2**32).normal(size=384).astype(np.float32)
            out.append(v / np.linalg.norm(v))
        return np.stack(out)


class FakeJudge:
    model = "claude-haiku-5-5"

    def __init__(self, verdict: dict | None = None):
        self.verdict = verdict if verdict is not None else {"score": 4, "gimmick": False, "ungrounded": False,
                                                            "reason": "solid", "category": "books"}
        self.calls: list[tuple[dict, dict | None]] = []

    def judge(self, quest, place):
        self.calls.append((quest, place))
        return self.verdict or None
