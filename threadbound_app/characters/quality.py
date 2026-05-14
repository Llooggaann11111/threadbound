from __future__ import annotations

from threadbound_app.characters.models import CharacterProfile


def build_ai_directive(profile: CharacterProfile) -> str:
    return (
        f"Write {profile.name} as {profile.title}: {profile.pronouns}, "
        f"driven by {profile.desire}, limited by the flaw that {profile.flaw}. "
        f"Keep scenes responsive to the vow: {profile.vow}"
    )


def quality_tags(profile: CharacterProfile) -> list[str]:
    tags = ["ai-ready", "story-hooked"]
    if len(profile.suggested_commands) >= 3:
        tags.append("playable")
    if profile.stat_focus in {"courage", "wit", "grace", "focus"}:
        tags.append("rules-ready")
    if profile.backstory and profile.memory and profile.vow:
        tags.append("narrative-rich")
    return tags


def summarize_for_log(profile: CharacterProfile) -> list[str]:
    return [
        f"{profile.name}, {profile.title}.",
        f"Look: {profile.signature_look}.",
        f"Desire: {profile.desire}. Flaw: {profile.flaw}.",
        f"Vow: {profile.vow}",
        f"Try: {', '.join(profile.suggested_commands[:3])}.",
    ]
