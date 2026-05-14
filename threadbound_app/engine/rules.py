from __future__ import annotations

from threadbound_app.models import Hero, Scene, StatName


ACTION_VERBS: dict[str, StatName] = {
    "attack": "courage",
    "fight": "courage",
    "break": "courage",
    "force": "courage",
    "challenge": "courage",
    "search": "wit",
    "study": "wit",
    "read": "wit",
    "inspect": "wit",
    "question": "wit",
    "sneak": "grace",
    "hide": "grace",
    "climb": "grace",
    "run": "grace",
    "dodge": "grace",
    "cast": "focus",
    "pray": "focus",
    "listen": "focus",
    "sense": "focus",
    "ward": "focus",
}


def detect_stat(action: str, fallback: StatName = "wit") -> StatName:
    words = action.lower().replace(",", " ").replace(".", " ").split()
    for word in words:
        if word in ACTION_VERBS:
            return ACTION_VERBS[word]
    if "?" in action:
        return "wit"
    return fallback


def add_memory(hero: Hero, text: str, limit: int = 12) -> None:
    hero.memory.append(text)
    hero.memory = hero.memory[-limit:]


def travel_risk(hero: Hero, scene: Scene) -> float:
    return min(0.10 + scene.danger * 0.035 + hero.omen * 0.018, 0.44)


def action_difficulty(hero: Hero, scene: Scene) -> int:
    return 9 + scene.danger + min(hero.omen, 5)


def advance_quest(hero: Hero, location: str) -> None:
    if location == "crossroads":
        hero.quests["silent_bell"] = "Learn the vow that silenced the bell."
    elif location == "library":
        hero.quests["silent_bell"] = "Find the silver door beneath the ruins."
    elif location == "ruins":
        hero.quests["silver_door"] = "Speak a fearless name at the Needle Spire."
    elif location == "spire":
        hero.quests["silver_door"] = "The Choir waits for you to choose a truth."


def is_finale_ready(hero: Hero) -> bool:
    return (
        hero.location == "spire"
        and hero.quests.get("silver_door") == "The Choir waits for you to choose a truth."
        and not hero.flags.get("finale_complete")
    )
