# AI-assisted: Claude Code; reviewed/modified by Phey.
"""POST /v1/onboarding, POST /v1/safety/check, POST /internal/generation/enqueue, /health, /metrics."""
from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, field_validator
from sidequest_ml.safety import rules
from sidequest_ml.taxonomy import CATEGORIES

from ..config import Settings, get_settings
from ..core.auth import User, verify_token
from ..core.errors import ApiError
from ..core.metrics import SAFETY_BLOCK_TOTAL
from ..deps import limited, ranker, repo
from ..ranking import Ranker
from ..repo import Repo

router = APIRouter(tags=["misc"])
SAFETY_VERSION = "rules-v1"  # classifier + LLM judge layers join here once they fit the server


# ---------------------------------------------------------------- onboarding
class Calibration(BaseModel):
    liked: list[UUID] = Field(default_factory=list, max_length=40)
    noped: list[UUID] = Field(default_factory=list, max_length=40)


class OnboardingIn(BaseModel):
    interests: list[str] = Field(min_length=1, max_length=12)
    time_pref: Literal["lt1h", "h1_2", "h2_4", "halfday"] | None = None
    price_pref: Literal["free", "budget", "splurge"] | None = None
    mobility: Literal["walk", "bike", "bus", "car"] | None = None
    group_pref: Literal["solo", "friends", "either"] | None = None
    calibration: Calibration = Field(default_factory=Calibration)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)

    @field_validator("interests")
    @classmethod
    def _known(cls, v: list[str]) -> list[str]:
        bad = [c for c in v if c not in CATEGORIES]
        if bad:
            raise ValueError(f"unknown categories: {bad}")
        return sorted(set(v))


@router.post("/v1/onboarding")
def onboarding(body: OnboardingIn, user: Annotated[User, Depends(limited("onboarding"))],
               rp: Annotated[Repo, Depends(repo)], rk: Annotated[Ranker, Depends(ranker)]):
    prefs = body.model_dump(mode="json", exclude={"lat", "lng"})
    prefs["origin"] = (body.lat, body.lng) if body.lat is not None and body.lng is not None else None
    rp.upsert_prefs(user.id, prefs | {"user_vector": None})  # store calibration first: liked quests are history
    uvec = rk.user_vector(user.id, prefs)
    rp.upsert_prefs(user.id, prefs | {"user_vector": uvec.tolist()})
    rk.invalidate(user.id)
    return {"ok": True, "user_vector_dim": int(uvec.shape[0])}


# ---------------------------------------------------------------- safety
class SafetyIn(BaseModel):
    title: str = Field("", max_length=60)
    hook: str = Field("", max_length=140)
    steps: list[Annotated[str, Field(max_length=300)]] = Field(default_factory=list, max_length=5)
    needs: list[Annotated[str, Field(max_length=80)]] = Field(default_factory=list, max_length=12)
    anywhere: bool = False
    est_minutes: int | None = None


@router.post("/v1/safety/check")
def safety_check(body: SafetyIn, user: Annotated[User, Depends(limited("safety", "limit_safety_per_min"))]):
    """Live safety chip while composing. Rules layer only for now; it fails closed (any error → 'caution')."""
    try:
        res = rules.check(body.model_dump())
        label, why = res.label, res.reasons
    except Exception:
        label, why = "caution", ["safety_check_error"]
    if label == "unsafe":
        SAFETY_BLOCK_TOTAL.labels("rules").inc()
    return {"label": label, "reasons": why, "layers": {"rules": label}, "model_version": SAFETY_VERSION}


# ---------------------------------------------------------------- internal
class EnqueueIn(BaseModel):
    place_ids: list[UUID] = Field(min_length=1, max_length=500)
    reason: Literal["new_place", "user_new_place", "gap_fill"]
    generator_version: str = Field("gen-v0", max_length=40)


@router.post("/internal/generation/enqueue")
def enqueue(body: EnqueueIn, request: Request, rp: Annotated[Repo, Depends(repo)],
            s: Annotated[Settings, Depends(get_settings)],
            x_internal_token: Annotated[str | None, Header()] = None):
    """Cron jobs send X-Internal-Token; the admin page (S30 "Run now") sends an admin's bearer token."""
    if not (s.internal_api_token and x_internal_token == s.internal_api_token):
        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer ") or not rp.is_admin(verify_token(auth[7:].strip(), s).id):
            raise ApiError(403, "forbidden", "Internal endpoint.")
    n = rp.enqueue_generation([str(p) for p in body.place_ids], body.reason, body.generator_version)
    return {"enqueued": n, "skipped_existing": len(body.place_ids) - n}


# ---------------------------------------------------------------- ops
@router.get("/health")
def health(request: Request, s: Annotated[Settings, Depends(get_settings)], deep: Annotated[bool, Query()] = False):
    out = {"status": "ok", "model_version": s.model_version, "safety_version": SAFETY_VERSION}
    if deep:
        try:
            request.app.state.repo.ping()
            out["db"] = "ok"
        except Exception:
            out |= {"status": "degraded", "db": "error"}
        out["judge_key"] = bool(s.anthropic_api_key)  # whether the publish quality judge can run (never the key)
        try:
            request.app.state.embedder.embed(["health check"])
            out["embedder"] = "ok"
        except Exception as e:
            out |= {"status": "degraded", "embedder": f"error: {type(e).__name__}"}
    return out


@router.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
