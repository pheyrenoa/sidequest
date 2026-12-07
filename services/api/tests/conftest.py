# AI-assisted: Claude Code; reviewed/modified by Phey.
from __future__ import annotations

import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.core.store import MemoryStore
from app.main import create_app

from .fake_repo import FakeEmbedder, FakeJudge, FakeRepo

SECRET = "test-secret-at-least-32-bytes-long!!"
USER = "00000000-0000-0000-0000-00000000abcd"


def token(sub: str = USER, secret: str = SECRET, exp_in: int = 3600, aud: str = "authenticated") -> str:
    return jwt.encode({"sub": sub, "aud": aud, "role": "authenticated", "exp": int(time.time()) + exp_in},
                      secret, algorithm="HS256")


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, env="test", supabase_jwt_secret=SECRET, internal_api_token="internal-test-token",
                    supabase_url="https://example.supabase.co")


@pytest.fixture
def repo() -> FakeRepo:
    return FakeRepo()


@pytest.fixture
def judge() -> FakeJudge:
    return FakeJudge()


@pytest.fixture
def client(settings, repo, judge):
    app = create_app(settings, repo=repo, store=MemoryStore(), embedder=FakeEmbedder(), judge=judge)
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        c.headers.update({"Authorization": f"Bearer {token()}"})
        yield c
