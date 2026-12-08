# AI-assisted: Claude Code; reviewed/modified by Phey.
"""POST /v1/events: batched, idempotent event log + LinUCB updates (rewards as in recsys/bandit.py `reward`).

Rewards: save/accept 0.6 · dismiss 0 · complete 1 + 0.1·(rating − 3) · an impression counts as 0 when it is the
3rd one in a row with no other action on that quest. Only events that carry the rec_id of a ranked list update
the bandit: the context x is read from that list, so the update uses exactly what the ranker saw."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

import numpy as np
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sidequest_ml.recsys.bandit import reward

from ..core.auth import User
from ..core.metrics import BANDIT_UPDATES_TOTAL, EVENTS_TOTAL
from ..deps import limited, ranker, repo
from ..ranking import Ranker
from ..repo import Repo

router = APIRouter(prefix="/v1", tags=["events"])

EventType = Literal["impression", "open", "save", "unsave", "dismiss", "accept", "abandon", "complete", "rate"]
INVALIDATES_FEED = {"save", "unsave", "dismiss", "accept", "complete"}
IGNORED_AFTER = 3


class EventIn(BaseModel):
    quest_id: UUID
    type: EventType
    value: float | None = Field(None, ge=0, le=5)  # rating for complete/rate
    rec_id: UUID | None = None
    position: int | None = Field(None, ge=0, le=1000)
    context: dict | None = None
    idempotency_key: str = Field(min_length=8, max_length=128)
    client_ts: datetime | None = None


class EventsIn(BaseModel):
    events: list[EventIn] = Field(min_length=1, max_length=100)


def event_reward(rp: Repo, user_id: str, e: dict) -> float | None:
    t = e["type"]
    if t in ("save", "accept", "dismiss"):
        return reward(t)
    if t == "complete":
        return reward("complete", int(e["value"]) if e.get("value") else None)
    if t == "impression" and rp.ignored_impressions(user_id, e["quest_id"]) == IGNORED_AFTER:
        return 0.0
    return None


@router.post("/events")
def post_events(body: EventsIn, user: Annotated[User, Depends(limited("events", "limit_events_per_min"))],
                rp: Annotated[Repo, Depends(repo)], rk: Annotated[Ranker, Depends(ranker)]):
    events = [e.model_dump(mode="json") for e in body.events]
    known = rp.existing_quest_ids(sorted({e["quest_id"] for e in events}))
    unknown = sorted({e["quest_id"] for e in events} - known)
    inserted = rp.insert_events(user.id, [e for e in events if e["quest_id"] in known])
    for e in inserted:
        EVENTS_TOTAL.labels(e["type"]).inc()

    bandit, recs, updates = None, {}, 0
    for e in inserted:
        if not e.get("rec_id"):
            continue
        r = event_reward(rp, user.id, e)
        if r is None:
            continue
        if e["rec_id"] not in recs:
            recs[e["rec_id"]] = rp.get_recommendation(e["rec_id"], user.id)
        item = next((i for i in (recs[e["rec_id"]] or {}).get("items", []) if i["quest_id"] == e["quest_id"]), None)
        if item is None:
            continue
        bandit = bandit or rk.bandit(user.id)
        bandit.update(np.asarray(item["x"], dtype=float), r)
        updates += 1
    if updates:
        rp.save_bandit(user.id, bandit.to_json())
        BANDIT_UPDATES_TOTAL.inc(updates)
    if any(e["type"] in INVALIDATES_FEED for e in inserted):
        rk.invalidate(user.id)
    return {"accepted": len(inserted), "duplicates": len(events) - len(inserted) - sum(e["quest_id"] in unknown for e in events),
            "unknown_quests": unknown, "bandit_updates": updates}
