# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Quest schema shared by the drafter, the labeling tool and the seed exporter.

Length/range limits mirror the `quests` table checks in supabase/migrations (title 5–60,
hook 10–140, 1–5 steps, 15–240 minutes), so anything that validates here can be inserted."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from ..taxonomy import CATEGORIES

PriceTier = Literal["free", "budget", "splurge"]
Setting = Literal["indoor", "outdoor", "either"]
GroupSize = Literal["solo", "friends", "any"]
Effort = Literal["low", "medium", "high"]
SafetyLabel = Literal["safe", "caution", "unsafe"]


class QuestDraft(BaseModel):
    title: str = Field(min_length=5, max_length=60)
    hook: str = Field(min_length=10, max_length=140)
    steps: list[str] = Field(min_length=1, max_length=5)
    est_minutes: int = Field(ge=15, le=240)
    price_tier: PriceTier
    setting: Setting
    group_size: GroupSize
    effort: Effort
    category: str
    tags: list[str] = Field(default_factory=list, max_length=6)
    needs: list[str] = Field(default_factory=list, max_length=6)  # Anywhere "What you need"

    @field_validator("category")
    @classmethod
    def _known_category(cls, v: str) -> str:
        if v not in CATEGORIES:
            raise ValueError(f"unknown category {v!r}")
        return v

    @field_validator("steps")
    @classmethod
    def _steps_nonempty(cls, v: list[str]) -> list[str]:
        v = [s.strip() for s in v if s.strip()]
        if not v or any(len(s) > 200 for s in v):
            raise ValueError("steps must be 1–5 non-empty strings of ≤ 200 chars")
        return v


def json_schema() -> dict:
    """Schema for Claude structured outputs: {"quests": [QuestDraft, ...]}.

    Structured outputs supports types/enums/required but not every length keyword, so lengths
    are stated in the prompt and enforced afterwards by QuestDraft validation."""
    s = {"type": "string"}
    quest = {
        "type": "object",
        "properties": {
            "title": s, "hook": s,
            "steps": {"type": "array", "items": s},
            "est_minutes": {"type": "integer"},
            "price_tier": {"type": "string", "enum": ["free", "budget", "splurge"]},
            "setting": {"type": "string", "enum": ["indoor", "outdoor", "either"]},
            "group_size": {"type": "string", "enum": ["solo", "friends", "any"]},
            "effort": {"type": "string", "enum": ["low", "medium", "high"]},
            "category": {"type": "string", "enum": list(CATEGORIES)},
            "tags": {"type": "array", "items": s},
            "needs": {"type": "array", "items": s},
        },
        "required": ["title", "hook", "steps", "est_minutes", "price_tier", "setting",
                     "group_size", "effort", "category", "tags", "needs"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        # No minItems on purpose: {"quests": []} is how the drafter skips a place that can't
        # support a good quest (see draft_quests.SYSTEM). Don't add a minimum here.
        "properties": {"quests": {"type": "array", "items": quest}},
        "required": ["quests"],
        "additionalProperties": False,
    }
