from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal


StatName = Literal["courage", "wit", "grace", "focus"]


@dataclass(frozen=True)
class Origin:
    key: str
    name: str
    stat: StatName
    item: str
    hook: str


@dataclass(frozen=True)
class Scene:
    key: str
    title: str
    description: str
    exits: list[str]
    danger: int
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class NPC:
    scene: str
    name: str
    role: str
    temper: str
    clue: str


@dataclass(frozen=True)
class Enemy:
    name: str
    hp: int
    attack: int
    reward: int
    tags: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class World:
    name: str
    tagline: str
    starting_scene: str
    origins: dict[str, Origin]
    scenes: dict[str, Scene]
    npcs: dict[str, NPC]
    enemies: list[Enemy]
    loot: list[str]
    finale_truths: list[str]


@dataclass
class Hero:
    name: str
    origin: str
    location: str
    hp: int = 24
    max_hp: int = 24
    courage: int = 1
    wit: int = 1
    grace: int = 1
    focus: int = 1
    gold: int = 6
    turn: int = 1
    omen: int = 0
    inventory: list[str] = field(default_factory=list)
    memory: list[str] = field(default_factory=list)
    companions: dict[str, int] = field(default_factory=dict)
    flags: dict[str, bool] = field(default_factory=dict)
    quests: dict[str, str] = field(default_factory=dict)
    profile: dict[str, Any] = field(default_factory=dict)

    def stat(self, stat_name: StatName) -> int:
        return int(getattr(self, stat_name))

    def boost(self, stat_name: StatName, amount: int = 1) -> None:
        setattr(self, stat_name, self.stat(stat_name) + amount)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Hero":
        return cls(**data)


@dataclass(frozen=True)
class RollResult:
    die: int
    modifier: int
    total: int
    difficulty: int
    success: bool
    stat: StatName

    def label(self) -> str:
        return f"Roll {self.die} + {self.stat} {self.modifier} = {self.total}"


@dataclass
class TurnResult:
    title: str
    body: list[str]
    hero: Hero
    kind: str = "narration"
    choices: list[str] = field(default_factory=list)
    roll: RollResult | None = None
    changed: dict[str, Any] = field(default_factory=dict)

    def as_text(self) -> str:
        lines = [self.title, "=" * len(self.title), *self.body]
        if self.choices:
            lines.append("Choices: " + ", ".join(self.choices))
        return "\n".join(lines)

    def to_payload(self, world: World) -> dict[str, Any]:
        scene = world.scenes[self.hero.location]
        return {
            "title": self.title,
            "body": self.body,
            "kind": self.kind,
            "choices": self.choices,
            "changed": self.changed,
            "roll": None if self.roll is None else asdict(self.roll),
            "hero": self.hero.to_dict(),
            "scene": {
                "key": scene.key,
                "title": scene.title,
                "description": scene.description,
                "exits": scene.exits,
                "danger": scene.danger,
                "tags": scene.tags,
            },
        }
