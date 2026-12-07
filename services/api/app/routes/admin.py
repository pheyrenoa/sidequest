# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Admin endpoints for S30 (web only, profiles.is_admin): moderation queue, approve/remove, generation runs.
"Run now for a place" uses POST /internal/generation/enqueue, which accepts an admin's bearer token.

Queue = quests waiting in `in_review` (flagged by the safety check) plus published quests with unresolved reports.
Approve publishes (the DB trigger stamps published_at and notifies the author "quest_approved") and, for a quest
at a new user-added place, enqueues that place's generation job (§12.4 trigger 2: once the post is live).
Remove sets status `removed`. Both resolve the quest's open reports."""
from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from ..config import Settings, get_settings
from ..core.auth import User
from ..core.errors import ApiError
from ..deps import limited, ranker, repo
from ..ranking import Ranker
from ..repo import Repo

router = APIRouter(prefix="/v1/admin", tags=["admin"])


def admin_user(user: Annotated[User, Depends(limited("admin"))], rp: Annotated[Repo, Depends(repo)]) -> User:
    if not rp.is_admin(user.id):
        raise ApiError(403, "forbidden", "Admins only.")
    return user


@router.get("/moderation")
def moderation(admin: Annotated[User, Depends(admin_user)], rp: Annotated[Repo, Depends(repo)],
               limit: Annotated[int, Query(ge=1, le=200)] = 50):
    items = rp.moderation_queue(limit)
    return {"count": len(items), "items": items}


def _decide(quest_id: UUID, status: str, admin: User, rp: Repo, rk: Ranker, s: Settings) -> dict:
    row = rp.moderate_quest(str(quest_id), status, admin.id, s.generator_version)
    if row is None:
        raise ApiError(404, "not_found", "No such quest.")
    if row.get("author_id"):
        rk.invalidate(row["author_id"])
    return row


@router.post("/quests/{quest_id}/approve")
def approve(quest_id: UUID, admin: Annotated[User, Depends(admin_user)], rp: Annotated[Repo, Depends(repo)],
            rk: Annotated[Ranker, Depends(ranker)], s: Annotated[Settings, Depends(get_settings)]):
    return _decide(quest_id, "published", admin, rp, rk, s)


@router.post("/quests/{quest_id}/remove")
def remove(quest_id: UUID, admin: Annotated[User, Depends(admin_user)], rp: Annotated[Repo, Depends(repo)],
           rk: Annotated[Ranker, Depends(ranker)], s: Annotated[Settings, Depends(get_settings)]):
    return _decide(quest_id, "removed", admin, rp, rk, s)


@router.get("/generation-runs")
def generation_runs(admin: Annotated[User, Depends(admin_user)], rp: Annotated[Repo, Depends(repo)],
                    limit: Annotated[int, Query(ge=1, le=100)] = 20):
    return {"items": rp.generation_runs(limit)}
