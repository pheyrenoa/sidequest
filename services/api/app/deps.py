# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Request dependencies: shared objects live on app.state (tests replace them there)."""
from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, Request

from .config import Settings, get_settings
from .core.auth import User, current_user
from .core.store import Store, check_rate
from .ranking import Ranker
from .repo import Repo


def repo(request: Request) -> Repo:
    return request.app.state.repo


def store(request: Request) -> Store:
    return request.app.state.store


def ranker(request: Request) -> Ranker:
    return request.app.state.ranker


def limited(route: str, limit_attr: str = "limit_default_per_min", window_s: int = 60) -> Callable:
    """Dependency: authenticated user, rate limited per route (§9.7)."""
    def dep(user: User = Depends(current_user), st: Store = Depends(store), s: Settings = Depends(get_settings)) -> User:
        check_rate(st, user.id, route, getattr(s, limit_attr), window_s=window_s)
        return user
    return dep


def embedder(request: Request):
    return request.app.state.embedder


def judge(request: Request):
    return request.app.state.judge
