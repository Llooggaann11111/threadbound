from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from threadbound_app.ai.base import StoryContext
from threadbound_app.ai.local import LocalStoryDirector


class OpenAICompatibleDirector:
    """Small client for OpenAI-compatible chat-completions APIs.

    The engine treats this as an optional enhancement. If the request fails,
    callers should use the local director fallback.
    """

    def __init__(self) -> None:
        self.endpoint = os.getenv("THREADBOUND_AI_ENDPOINT", "https://api.openai.com/v1/chat/completions")
        self.model = os.getenv("THREADBOUND_AI_MODEL", "gpt-4o-mini")
        self.api_key = os.getenv("OPENAI_API_KEY", "")
        self.fallback = LocalStoryDirector()

    def system_name(self) -> str:
        return "openai-compatible"

    def scene_intro(self, context: StoryContext) -> list[str]:
        prompt = self._prompt(context, "Describe the current RPG scene in 2 concise paragraphs.")
        return self._complete(prompt) or self.fallback.scene_intro(context)

    def action_result(self, context: StoryContext) -> list[str]:
        prompt = self._prompt(
            context,
            "Narrate the result of the player's action in 2 concise paragraphs. Preserve the roll facts.",
        )
        return self._complete(prompt) or self.fallback.action_result(context)

    def _prompt(self, context: StoryContext, instruction: str) -> str:
        roll = "No roll."
        if context.roll is not None:
            roll = (
                f"Roll: d20={context.roll.die}, stat={context.roll.stat}, "
                f"modifier={context.roll.modifier}, total={context.roll.total}, "
                f"difficulty={context.roll.difficulty}, success={context.roll.success}."
            )
        return "\n".join(
            [
                instruction,
                "Use only original Threadbound lore. Do not imitate or quote any proprietary app.",
                f"World: {context.world.name} - {context.world.tagline}",
                f"Hero: {context.hero.name}, {context.hero.origin}, HP {context.hero.hp}/{context.hero.max_hp}.",
                f"Scene: {context.scene.title}. {context.scene.description}",
                f"Command: {context.command}",
                f"Outcome: {context.outcome}",
                roll,
                "Recent memories: " + " | ".join(context.hero.memory[-5:]),
            ]
        )

    def _complete(self, prompt: str) -> list[str] | None:
        if not self.api_key:
            return None
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": "You are a concise, original fantasy RPG narrator."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.8,
            "max_tokens": 260,
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError):
            return None
        content = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        return lines or None
