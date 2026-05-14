from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from threadbound_app.models import Hero, RollResult, Scene, World


@dataclass(frozen=True)
class StoryContext:
    world: World
    hero: Hero
    scene: Scene
    command: str
    roll: RollResult | None = None
    outcome: str = "neutral"


class StoryDirector(Protocol):
    def scene_intro(self, context: StoryContext) -> list[str]:
        ...

    def action_result(self, context: StoryContext) -> list[str]:
        ...

    def system_name(self) -> str:
        ...
