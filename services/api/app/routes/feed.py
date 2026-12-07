# AI-assisted: Claude Code; reviewed/modified by Phey.
"""GET /v1/feed, GET /v1/explain/{rec_id}, GET /v1/fresh (§10.4)."""
from __future__ import annotations

import time
from typing import Annotated
from uuid import UUID

import numpy as np
from fastapi import APIRouter, Depends, Query

from ..core.auth import User
from ..core.errors import ApiError
from ..core.metrics import FEED_LATENCY
from ..deps import limited, ranker, repo
from ..ranking import Ranker, card, reasons
from ..repo import Filters, Repo

router = APIRouter(prefix="/v1", tags=["feed"])

ALLOWED = {"time": {"lt1h", "h1_2", "h2_4", "halfday"}, "price": {"free", "budget", "splurge"},
           "dist": {"close", "far", "anywhere"}, "who": {"solo", "friends"}}


def _multi(name: str, raw: str | None) -> list[str]:
    vals = [v for v in (raw or "").split(",") if v]
    bad = [v for v in vals if v not in ALLOWED[name]]
    if bad:
        raise ApiError(422, "invalid_request", f"Unknown {name} filter: {', '.join(bad)}. "
                                               f"Allowed: {', '.join(sorted(ALLOWED[name]))}.")
    return sorted(set(vals))


@router.get("/feed")
def feed(user: Annotated[User, Depends(limited("feed"))], rk: Annotated[Ranker, Depends(ranker)],
         cursor: Annotated[int, Query(ge=0, le=1000)] = 0,
         time_: Annotated[str | None, Query(alias="time")] = None, price: str | None = None,
         dist: str | None = None, who: str | None = None,
         lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
         lng: Annotated[float | None, Query(ge=-180, le=180)] = None):
    f = Filters(time=_multi("time", time_), price=_multi("price", price), dist=_multi("dist", dist),
                who=_multi("who", who))
    t0 = time.perf_counter()
    out = rk.feed(user.id, f, lat, lng, cursor)
    FEED_LATENCY.labels(str(out["cached"]).lower()).observe(time.perf_counter() - t0)
    return out


@router.get("/explain/{rec_id}")
def explain(rec_id: UUID, quest_id: UUID, user: Annotated[User, Depends(limited("explain"))],
            rk: Annotated[Ranker, Depends(ranker)], rp: Annotated[Repo, Depends(repo)]):
    rec = rp.get_recommendation(str(rec_id), user.id)
    item = next((i for i in (rec or {}).get("items", []) if i["quest_id"] == str(quest_id)), None)
    quest = rp.quest_brief(str(quest_id)) if item else None
    if not item or not quest:
        raise ApiError(404, "not_found", "No such recommendation for this quest.")
    b = rk.bandit(user.id)
    theta = np.linalg.solve(b.A, b.b)
    prefs = rp.get_prefs(user.id) or {}
    done = rp.nearest_done(user.id, quest["item_vector"], quest["id"]) if quest.get("item_vector") else None
    return {"rec_id": str(rec_id), "quest_id": quest["id"], "position": item["position"],
            "model_version": rec["model_version"],
            "reasons": reasons(theta, np.asarray(item["x"]), quest, prefs.get("interests"), done, limit=4)}


@router.get("/fresh")
def fresh(user: Annotated[User, Depends(limited("fresh"))], rp: Annotated[Repo, Depends(repo)],
          days: Annotated[int, Query(ge=1, le=30)] = 7, limit: Annotated[int, Query(ge=1, le=50)] = 20):
    return {"items": [card(r) | {"published_at": r.get("published_at")} for r in rp.fresh(days, limit)]}
