# AI-assisted: Claude Code; reviewed/modified by Phey.
"""POST /v1/quests/publish: validate → safety → quality judge → embed → item vector → insert.

- Safety: rules layer, then the judge's LLM safety label (same call as the quality score). Either one saying
  unsafe → 422 `unsafe_content`, nothing stored; caution → stored `in_review` (user posts flagged caution always
  go to review); safe → published right away. If the judge call fails, the rules verdict alone applies.
- Spin-offs: the server works out which steps changed by comparing with the parent; at least one must change.
- Category: the place's category when posting at an existing place, otherwise the judge's pick.
- Photos are uploaded by the app to storage under `{user_id}/…` first; this endpoint attaches them (≤ 6)."""
from __future__ import annotations

import logging
import uuid
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator
from sidequest_ml.data.export_seed import xp_for
from sidequest_ml.safety import rules
from sidequest_ml.serving.features import Towers, quest_text
from sidequest_ml.taxonomy import CATEGORIES

from ..config import Settings, get_settings
from ..core.auth import User
from ..core.errors import ApiError
from ..core.metrics import FALLBACK_TOTAL, SAFETY_BLOCK_TOTAL
from ..deps import embedder, judge, limited, ranker, repo
from ..embedder import Embedder
from ..judge import QualityJudge
from ..ranking import Ranker
from ..repo import Repo
from .misc import SAFETY_VERSION

router = APIRouter(prefix="/v1", tags=["publish"])
log = logging.getLogger("api.publish")

Step = Annotated[str, Field(min_length=3, max_length=300)]


class NewPlace(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    address: str | None = Field(None, max_length=160)


class PublishIn(BaseModel):
    title: str = Field(min_length=5, max_length=60)
    hook: str = Field(min_length=10, max_length=140)
    steps: list[Step] = Field(min_length=1, max_length=5)
    needs: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=12)
    anywhere: bool = False
    place_id: UUID | None = None
    new_place: NewPlace | None = None
    est_minutes: int = Field(ge=15, le=240)
    price_tier: Literal["free", "budget", "splurge"]
    setting: Literal["indoor", "outdoor", "either"] = "either"
    group_size: Literal["solo", "friends", "any"] = "any"
    tags: list[Annotated[str, Field(min_length=1, max_length=30)]] = Field(default_factory=list, max_length=8)
    parent_quest_id: UUID | None = None
    photo_paths: list[Annotated[str, Field(min_length=3, max_length=300)]] = Field(default_factory=list, max_length=6)
    cover_index: int | None = Field(None, ge=0, le=5)

    @model_validator(mode="after")
    def _where_and_cover(self):
        if self.anywhere and (self.place_id or self.new_place):
            raise ValueError("an Anywhere quest can't have a place")
        if not self.anywhere and (self.place_id is None) == (self.new_place is None):
            raise ValueError("give exactly one of place_id or new_place (or set anywhere)")
        if self.cover_index is not None and self.cover_index >= len(self.photo_paths):
            raise ValueError("cover_index must point at one of photo_paths")
        return self


def changed_steps(steps: list[str], parent_steps: list[str]) -> list[int]:
    norm = lambda s: " ".join(s.split()).lower()  # noqa: E731
    return [i for i, s in enumerate(steps) if i >= len(parent_steps) or norm(s) != norm(parent_steps[i])]


def pick_category(place: dict | None, verdict: dict | None, tags: list[str]) -> str:
    if place and place.get("category") in CATEGORIES:
        return place["category"]
    if verdict and verdict.get("category") in CATEGORIES:
        return verdict["category"]
    return next((t for t in tags if t in CATEGORIES), "hidden_gems")


@router.post("/quests/publish", status_code=201)
def publish(body: PublishIn,
            user: Annotated[User, Depends(limited("publish", "limit_publish_per_day", window_s=86400))],
            rp: Annotated[Repo, Depends(repo)], rk: Annotated[Ranker, Depends(ranker)],
            emb: Annotated[Embedder, Depends(embedder)], jd: Annotated[QualityJudge, Depends(judge)],
            s: Annotated[Settings, Depends(get_settings)]):
    q = body.model_dump(mode="json")
    # -- validate references
    bad = [p for p in body.photo_paths if not p.startswith(f"{user.id}/") or ".." in p]
    if bad:
        raise ApiError(422, "invalid_request", "Photos must be uploaded under your own folder.")
    place = rp.place_brief(str(body.place_id)) if body.place_id else None
    if body.place_id and not place:
        raise ApiError(422, "invalid_request", "That place isn't in the catalog (or has ended).")
    changed: list[int] = []
    if body.parent_quest_id:
        parent = rp.quest_for_spinoff(str(body.parent_quest_id))
        if not parent or parent["status"] != "published":
            raise ApiError(422, "invalid_request", "You can only spin off a published quest.")
        changed = changed_steps(body.steps, parent["steps"])
        if not changed:
            raise ApiError(422, "spinoff_unchanged", "Change at least one step to make a spin-off.")

    # -- safety (fails closed: an error in the check sends the quest to review)
    try:
        res = rules.check(q)
        label, reasons = res.label, res.reasons
    except Exception:
        log.exception("safety rules failed")
        label, reasons = "caution", ["safety_check_error"]
    rules_layer = {"label": label, "reasons": list(reasons)}
    if label == "unsafe":
        SAFETY_BLOCK_TOTAL.labels("rules").inc()
        raise ApiError(422, "unsafe_content", "This quest didn't pass the safety check: " + ", ".join(reasons) + ".")

    # -- quality judge (fails open)
    judge_place = place or ({"name": body.new_place.name, "address": body.new_place.address} if body.new_place else None)
    verdict = jd.judge(q, judge_place)
    if verdict is None:
        FALLBACK_TOTAL.labels("quality_judge").inc()
    # -- LLM safety label from the same call: can only make the verdict stricter
    llm_safety = (verdict or {}).get("safety")
    if llm_safety == "unsafe":
        SAFETY_BLOCK_TOTAL.labels("llm").inc()
        raise ApiError(422, "unsafe_content", "This quest didn't pass the safety check: " +
                       (verdict.get("safety_reason") or "it could put someone in danger") )
    if llm_safety == "caution" and label == "safe":
        label, reasons = "caution", reasons + ["llm_caution"]
    category = pick_category(place, verdict, body.tags)

    # -- embedding + item vector
    # If embedding fails, still store the quest but send it to review (it can't be ranked without vectors).
    towers: Towers = rk.towers
    try:
        embedding = emb.embed([quest_text(q)])[0]
        item_vector = towers.item_vector(embedding, category, body.price_tier)
    except Exception:
        log.exception("embedding failed")
        FALLBACK_TOTAL.labels("embedder").inc()
        embedding = item_vector = None

    row = rp.insert_user_quest(q | {
        "author_id": user.id, "parent_quest_id": str(body.parent_quest_id) if body.parent_quest_id else None,
        "changed_steps": changed, "status": "in_review" if label == "caution" or embedding is None else "published",
        "safety_label": label, "safety_layers": {"rules": rules_layer,
                          **({"llm": {"label": llm_safety, "reason": verdict.get("safety_reason"), "model": jd.model}}
                             if llm_safety else {})},
        "safety_version": SAFETY_VERSION, "xp": xp_for(body.est_minutes, "medium"),
        "quality_score": verdict["score"] if verdict else None, "quality_model": jd.model if verdict else None,
        "category": category, "embedding": embedding.tolist() if embedding is not None else None,
        "item_vector": item_vector.tolist() if item_vector is not None else None,
        "tags": sorted(set(body.tags) | {category}), "generator_version": s.generator_version,
        "new_place": (q["new_place"] | {"ref": uuid.uuid4().hex[:12]}) if body.new_place else None})
    rk.invalidate(user.id)
    return {"quest_id": row["id"], "serial_no": row["serial_no"], "status": row["status"],
            "place_id": row["place_id"], "category": category, "changed_steps": changed,
            "safety": {"label": label, "reasons": reasons},
            "quality_score": verdict["score"] if verdict else None}
