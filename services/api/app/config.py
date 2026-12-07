# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Settings from env vars (Render dashboard in prod, services/api/.env locally). Nothing secret has a default."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ARTIFACTS = Path(__file__).parent / "artifacts"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=Path(__file__).parents[1] / ".env", extra="ignore")

    env: str = "dev"  # dev | test | prod
    database_url: str = ""  # Postgres connection string (Supabase pooler, service role)
    supabase_url: str = ""
    supabase_jwt_jwks_url: str = ""  # default: {supabase_url}/auth/v1/.well-known/jwks.json
    supabase_jwt_secret: str = ""  # only for projects still on the legacy HS256 secret (e.g. old local stacks)
    jwt_audience: str = "authenticated"
    upstash_redis_rest_url: str = ""  # empty → in-memory cache/limits (fine for one dev process, not prod)
    upstash_redis_rest_token: str = ""
    internal_api_token: str = ""  # cron jobs call /internal/* with this in X-Internal-Token
    sentry_dsn: str = ""
    anthropic_api_key: str = ""  # quality judge at publish (Claude Haiku 5.5)
    fastembed_cache_dir: Path = Path(__file__).parents[1] / ".fastembed_cache"
    generator_version: str = "gen-v0"  # generation_jobs enqueued for new user places
    cors_origins: str = "*"  # comma-separated; the Vercel web export origin in prod

    # Ranking (APP_BLUEPRINT.md §12.2; values chosen in E4 / ITERATIONS.md #1)
    bandit_alpha: float = 0.1
    quality_beta: float = 0.3
    crowd_prior: float = 0.5
    candidate_pool: int = 200
    ranked_list_size: int = 50  # ranked once per cache fill, then paged
    page_size: int = 10
    feed_cache_ttl_s: int = 300
    crowd_cache_ttl_s: int = 600

    # Rate limits per user per minute (§9.7)
    limit_default_per_min: int = 60
    limit_events_per_min: int = 120
    limit_safety_per_min: int = 30
    limit_publish_per_day: int = 10

    @property
    def jwks_url(self) -> str:
        return self.supabase_jwt_jwks_url or (f"{self.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
                                              if self.supabase_url else "")

    @property
    def model_version(self) -> str:
        return f"tt-d32+linucb-a{self.bandit_alpha}-b{self.quality_beta}-crowd{self.crowd_prior}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
