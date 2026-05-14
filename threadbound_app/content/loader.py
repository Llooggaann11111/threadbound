from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from threadbound_app.models import Enemy, NPC, Origin, Scene, World


def load_world(path: str | Path | None = None) -> World:
    if path is None:
        raw = resources.files(__package__).joinpath("default_world.json").read_text(encoding="utf-8")
    else:
        raw = Path(path).read_text(encoding="utf-8")
    return parse_world(json.loads(raw))


def parse_world(data: dict[str, Any]) -> World:
    origins = {
        key: Origin(key=key, **value)
        for key, value in data["origins"].items()
    }
    scenes = {
        key: Scene(key=key, **value)
        for key, value in data["scenes"].items()
    }
    npcs = {
        key: NPC(scene=key, **value)
        for key, value in data["npcs"].items()
    }
    enemies = [Enemy(**enemy) for enemy in data["enemies"]]
    return World(
        name=data["name"],
        tagline=data["tagline"],
        starting_scene=data["starting_scene"],
        origins=origins,
        scenes=scenes,
        npcs=npcs,
        enemies=enemies,
        loot=list(data["loot"]),
        finale_truths=list(data["finale_truths"]),
    )
