from __future__ import annotations

import hashlib
import random
from dataclasses import replace
from typing import Any

from threadbound_app.characters.models import CharacterProfile
from threadbound_app.characters.quality import build_ai_directive, quality_tags
from threadbound_app.characters.tables import (
    DESIRES,
    FLAWS,
    LIFE_PATHS,
    MEMORIES,
    NAME_ENDINGS,
    NAME_ROOTS,
    PALETTES,
    PRONOUNS,
    SIGNATURE_LOOKS,
    STAT_COMMANDS,
    TITLES,
    VOWS,
)
from threadbound_app.models import StatName, World


VALID_STATS: set[str] = {"courage", "wit", "grace", "focus"}


class CharacterGenerator:
    def __init__(self, world: World) -> None:
        self.world = world

    def random_profile(self, seed: int | str | None = None, origin_key: str | None = None) -> CharacterProfile:
        rng = random.Random(_stable_seed(seed))
        selected_origin_key = origin_key if origin_key in self.world.origins else rng.choice(list(self.world.origins))
        origin = self.world.origins[selected_origin_key]
        life_path = rng.choice(LIFE_PATHS)
        stat_focus = _as_stat(life_path["stat"], fallback=origin.stat)
        name = f"{rng.choice(NAME_ROOTS)} {rng.choice(NAME_ENDINGS)}"
        desire = rng.choice(DESIRES)
        flaw = rng.choice(FLAWS)
        vow = rng.choice(VOWS)
        memory = rng.choice(MEMORIES)
        title = rng.choice(TITLES)
        profile = CharacterProfile(
            name=name,
            title=f"{title} ({life_path['label']})",
            origin_key=selected_origin_key,
            origin_name=origin.name,
            pronouns=rng.choice(PRONOUNS),
            stat_focus=stat_focus,
            starting_item=str(life_path["item"]),
            signature_look=rng.choice(SIGNATURE_LOOKS),
            desire=desire,
            flaw=flaw,
            vow=vow,
            backstory=_backstory(name, origin.name, str(life_path["label"]), desire, flaw),
            memory=memory,
            palette=rng.choice(PALETTES),
            suggested_commands=_commands(stat_focus),
            ai_directive="",
            quality_tags=[str(life_path["tag"])],
        )
        return self._finish(profile)

    def custom_profile(self, data: dict[str, Any]) -> CharacterProfile:
        origin_key = str(data.get("origin_key") or data.get("origin") or "1")
        if origin_key not in self.world.origins:
            origin_key = "1"
        origin = self.world.origins[origin_key]
        stat_focus = _as_stat(data.get("stat_focus"), fallback=origin.stat)
        name = _clean(data.get("name"), "Wanderer", 40)
        title = _clean(data.get("title"), "Custom Threadbound Hero", 72)
        desire = _clean(data.get("desire"), "to learn why the road chose them", 130)
        flaw = _clean(data.get("flaw"), "keeps moving before the truth catches up", 130)
        vow = _clean(data.get("vow"), "I will answer the silent bell.", 150)
        look = _clean(data.get("signature_look") or data.get("look"), "travel-worn gear with one impossible detail", 140)
        item = _clean(data.get("starting_item") or data.get("item"), origin.item, 80)
        memory = _clean(data.get("memory"), "A road sign once turned to face them by name.", 160)
        profile = CharacterProfile(
            name=name,
            title=title,
            origin_key=origin_key,
            origin_name=origin.name,
            pronouns=_clean(data.get("pronouns"), "they/them", 24),
            stat_focus=stat_focus,
            starting_item=item,
            signature_look=look,
            desire=desire,
            flaw=flaw,
            vow=vow,
            backstory=_clean(
                data.get("backstory"),
                f"{name} came to the Bellwether Crossroads as a {origin.name.lower()} carrying a private vow.",
                260,
            ),
            memory=memory,
            palette=_palette(data.get("palette")),
            suggested_commands=_commands(stat_focus),
            ai_directive="",
            quality_tags=["custom"],
        )
        return self._finish(profile)

    def _finish(self, profile: CharacterProfile) -> CharacterProfile:
        with_ai = replace(profile, ai_directive=build_ai_directive(profile))
        return replace(with_ai, quality_tags=sorted(set(with_ai.quality_tags + quality_tags(with_ai))))


def _stable_seed(seed: int | str | None) -> int | None:
    if seed is None or seed == "":
        return None
    if isinstance(seed, int):
        return seed
    digest = hashlib.sha256(str(seed).encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def _as_stat(value: object, fallback: StatName) -> StatName:
    candidate = str(value or "").lower()
    return candidate if candidate in VALID_STATS else fallback


def _commands(stat: StatName) -> list[str]:
    return [*STAT_COMMANDS[stat], "memory", "quests"]


def _backstory(name: str, origin_name: str, life_path: str, desire: str, flaw: str) -> str:
    path_article = "an" if life_path[:1].lower() in {"a", "e", "i", "o", "u"} else "a"
    origin_article = "an" if origin_name[:1].lower() in {"a", "e", "i", "o", "u"} else "a"
    return (
        f"{name} was known as {path_article} {life_path.lower()} before the roads began changing. "
        f"As {origin_article} {origin_name.lower()}, their aim is {desire}, but {flaw}."
    )


def _clean(value: object, fallback: str, limit: int) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return fallback
    return text[:limit]


def _palette(value: object) -> list[str]:
    if isinstance(value, list):
        cleaned = [_clean(item, "", 24) for item in value if _clean(item, "", 24)]
        return cleaned[:4] or ["ember", "moss", "moonlight"]
    if isinstance(value, str) and value.strip():
        return [_clean(item, "", 24) for item in value.split(",") if _clean(item, "", 24)][:4]
    return ["ember", "moss", "moonlight"]
