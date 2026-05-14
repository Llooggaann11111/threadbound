from __future__ import annotations

import os

from threadbound_app.ai.base import StoryDirector
from threadbound_app.ai.local import LocalStoryDirector
from threadbound_app.ai.openai_compatible import OpenAICompatibleDirector


def build_director(provider: str | None = None) -> StoryDirector:
    selected = (provider or os.getenv("THREADBOUND_AI_PROVIDER") or "local").lower()
    if selected in {"openai", "openai-compatible", "remote"}:
        return OpenAICompatibleDirector()
    return LocalStoryDirector()
