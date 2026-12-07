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


def limited(route: str, per_min_attr: str = "limit_default_per_min") -> Callable:
    """Dependency: authenticated user, rate limited per route (§9.7)."""
    def dep(user: User = Depends(current_user), st: Store = Depends(store), s: Settings = Depends(get_settings)) -> User:
        check_rate(st, user.id, route, getattr(s, per_min_attr))
        return user
    return dep
