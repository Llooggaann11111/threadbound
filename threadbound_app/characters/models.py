from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from threadbound_app.models import StatName


@dataclass(frozen=True)
class CharacterProfile:
    name: str
    title: str
    origin_key: str
    origin_name: str
    pronouns: str
    stat_focus: StatName
    starting_item: str
    signature_look: str
    desire: str
    flaw: str
    vow: str
    backstory: str
    memory: str
    palette: list[str] = field(default_factory=list)
    suggested_commands: list[str] = field(default_factory=list)
    ai_directive: str = ""
    quality_tags: list[str] = field(default_factory=list)

    def to_payload(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> "CharacterProfile":
        allowed = set(cls.__dataclass_fields__)
        data = {key: payload[key] for key in allowed if key in payload}
        return cls(
            name=str(data.get("name") or "Wanderer"),
            title=str(data.get("title") or "Threadbound Wanderer"),
            origin_key=str(data.get("origin_key") or "1"),
            origin_name=str(data.get("origin_name") or "Lantern Knight"),
            pronouns=str(data.get("pronouns") or "they/them"),
            stat_focus=data.get("stat_focus") or "focus",
            starting_item=str(data.get("starting_item") or "keepsake charm"),
            signature_look=str(data.get("signature_look") or "travel-worn cloak with bright stitching"),
            desire=str(data.get("desire") or "to learn why the roads remember them"),
            flaw=str(data.get("flaw") or "keeps walking when rest would save them"),
            vow=str(data.get("vow") or "to answer the silent bell"),
            backstory=str(data.get("backstory") or "They arrived at the crossroads with one true memory missing."),
            memory=str(data.get("memory") or "A bell rang once, and someone important vanished."),
            palette=list(data.get("palette") or ["ember", "moss", "moonlight"]),
            suggested_commands=list(data.get("suggested_commands") or ["look", "talk", "search the road sign"]),
            ai_directive=str(data.get("ai_directive") or ""),
            quality_tags=list(data.get("quality_tags") or ["balanced"]),
        )
