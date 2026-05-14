from __future__ import annotations

from threadbound_app.ai.base import StoryContext, StoryDirector
from threadbound_app.ai.director import build_director
from threadbound_app.characters import CharacterGenerator, CharacterProfile
from threadbound_app.characters.quality import summarize_for_log
from threadbound_app.content.loader import load_world
from threadbound_app.engine.dice import Dice
from threadbound_app.engine.rules import (
    action_difficulty,
    add_memory,
    advance_quest,
    detect_stat,
    is_finale_ready,
    travel_risk,
)
from threadbound_app.models import Enemy, Hero, TurnResult, World


class GameEngine:
    def __init__(
        self,
        world: World | None = None,
        dice: Dice | None = None,
        director: StoryDirector | None = None,
    ) -> None:
        self.world = world or load_world()
        self.dice = dice or Dice.from_seed()
        self.director = director or build_director()

    def new_hero(self, name: str, origin_key: str) -> Hero:
        origin = self.world.origins[origin_key]
        hero = Hero(
            name=name.strip() or "Wanderer",
            origin=origin.name,
            location=self.world.starting_scene,
        )
        hero.inventory.append(origin.item)
        hero.memory.append(origin.hook)
        hero.boost(origin.stat)
        hero.quests["silent_bell"] = "Find why the crossroads bell cannot ring."
        return hero

    def character_generator(self) -> CharacterGenerator:
        return CharacterGenerator(self.world)

    def generate_character(self, seed: int | str | None = None, origin_key: str | None = None) -> CharacterProfile:
        return self.character_generator().random_profile(seed=seed, origin_key=origin_key)

    def custom_character(self, data: dict[str, object]) -> CharacterProfile:
        return self.character_generator().custom_profile(data)

    def new_hero_from_profile(self, profile: CharacterProfile) -> Hero:
        origin_key = profile.origin_key if profile.origin_key in self.world.origins else "1"
        hero = self.new_hero(profile.name, origin_key)
        hero.profile = profile.to_payload()
        if profile.starting_item not in hero.inventory:
            hero.inventory.append(profile.starting_item)
        if profile.stat_focus in {"courage", "wit", "grace", "focus"}:
            hero.boost(profile.stat_focus)
        for line in [profile.backstory, profile.memory, f"Vow: {profile.vow}"]:
            add_memory(hero, line)
        hero.quests["personal_vow"] = profile.vow
        return hero

    def profile_summary(self, hero: Hero) -> TurnResult:
        if not hero.profile:
            return TurnResult("Character Profile", ["No custom profile is attached to this run."], hero, kind="profile")
        profile = CharacterProfile.from_payload(hero.profile)
        return TurnResult("Character Profile", summarize_for_log(profile), hero, kind="profile")

    def describe(self, hero: Hero) -> TurnResult:
        scene = self.world.scenes[hero.location]
        context = StoryContext(self.world, hero, scene, "look")
        return TurnResult(
            title=scene.title,
            body=self.director.scene_intro(context),
            hero=hero,
            choices=[f"go {exit_name}" for exit_name in scene.exits],
        )

    def help(self, hero: Hero) -> TurnResult:
        return TurnResult(
            title="Commands",
            body=[
                "look, go PLACE, talk, rest, inventory, memory, quests, stats, profile, save, load, quit.",
                "You can also type freeform actions like: sneak through the red-thread door.",
            ],
            hero=hero,
            kind="help",
        )

    def status(self, hero: Hero) -> TurnResult:
        return TurnResult(
            title="Status",
            body=[
                f"{hero.name} | {hero.origin} | HP {hero.hp}/{hero.max_hp} | gold {hero.gold} | omen {hero.omen}",
                f"courage {hero.courage}  wit {hero.wit}  grace {hero.grace}  focus {hero.focus}",
            ],
            hero=hero,
            kind="status",
        )

    def inventory(self, hero: Hero) -> TurnResult:
        return TurnResult(
            title="Inventory",
            body=hero.inventory[:] or ["Your pack is empty."],
            hero=hero,
            kind="inventory",
        )

    def memory(self, hero: Hero) -> TurnResult:
        return TurnResult(
            title="Memory",
            body=hero.memory[:] or ["No memories have taken root yet."],
            hero=hero,
            kind="memory",
        )

    def quests(self, hero: Hero) -> TurnResult:
        return TurnResult(
            title="Quests",
            body=[f"{key.replace('_', ' ').title()}: {value}" for key, value in hero.quests.items()],
            hero=hero,
            kind="quests",
        )

    def travel(self, hero: Hero, destination: str, allow_encounter: bool = True) -> list[TurnResult]:
        destination = destination.lower().strip()
        current = self.world.scenes[hero.location]
        if destination not in current.exits:
            return [
                TurnResult(
                    title="No Road",
                    body=[f"You cannot reach {destination!r} from here."],
                    hero=hero,
                    kind="error",
                )
            ]

        hero.location = destination
        hero.turn += 1
        results = [
            TurnResult(
                title="Travel",
                body=[f"You take the road toward {self.world.scenes[destination].title}."],
                hero=hero,
                kind="travel",
            )
        ]
        if allow_encounter and self.dice.chance(travel_risk(hero, self.world.scenes[destination])):
            results.append(self.auto_encounter(hero))
        results.append(self.describe(hero))
        return results

    def talk(self, hero: Hero) -> TurnResult:
        scene = self.world.scenes[hero.location]
        npc = self.world.npcs[hero.location]
        difficulty = 10 + scene.danger
        roll = self.dice.roll(hero, "wit", difficulty)

        if roll.success:
            relationship = hero.companions.get(npc.name, 0)
            hero.companions[npc.name] = relationship + 1
            add_memory(hero, f"{npc.name} trusted you with this: {npc.clue}")
            advance_quest(hero, hero.location)
            body = [
                f"{npc.name} studies you, then decides you are worth the risk.",
                f"{roll.label()} against difficulty {difficulty}.",
                npc.clue,
            ]
            kind = "talk-success"
        else:
            hero.omen += 1
            body = [
                f"{npc.name} answers carefully, keeping the sharpest truths hidden.",
                f"{roll.label()} against difficulty {difficulty}.",
                "The silence around you thickens.",
            ]
            kind = "talk-failure"
        return TurnResult(title=npc.name, body=body, hero=hero, kind=kind, roll=roll)

    def rest(self, hero: Hero) -> TurnResult:
        recovered = self.dice.between(4, 8) + hero.focus
        hero.hp = min(hero.max_hp, hero.hp + recovered)
        hero.turn += 1
        body = [f"You bind wounds, drink water, and recover {recovered} HP."]
        if self.dice.chance(0.25 + hero.omen * 0.03):
            roll = self.dice.roll(hero, "focus", 13)
            if roll.success:
                hero.omen = max(0, hero.omen - 1)
                add_memory(hero, "You dreamed of a bell ringing once beneath dark water.")
                body.append(f"{roll.label()} against difficulty 13. You wake steadier. Omen falls.")
            else:
                hero.hp = max(1, hero.hp - 3)
                hero.omen += 1
                body.append(f"{roll.label()} against difficulty 13. You wake cold and shaken.")
            return TurnResult("Rest", body, hero, kind="rest", roll=roll)
        return TurnResult("Rest", body, hero, kind="rest")

    def freeform(self, hero: Hero, command: str) -> TurnResult:
        scene = self.world.scenes[hero.location]
        fallback = self.dice.choice(["courage", "wit", "grace", "focus"])
        stat = detect_stat(command, fallback=fallback)
        difficulty = action_difficulty(hero, scene)
        roll = self.dice.roll(hero, stat, difficulty)

        if roll.success:
            changed = self._benefit(hero, command, stat)
            outcome = "success"
        else:
            changed = self._cost(hero, command)
            outcome = "failure"

        context = StoryContext(self.world, hero, scene, command, roll, outcome)
        body = self.director.action_result(context)
        if changed.get("line"):
            body.insert(0, changed["line"])
        if hero.hp <= 0:
            body.extend(self._last_chance(hero, stat))

        hero.turn += 1
        return TurnResult(
            title="The World Answers",
            body=body,
            hero=hero,
            kind=f"action-{outcome}",
            roll=roll,
            changed=changed,
        )

    def finale(self, hero: Hero, choice: str) -> TurnResult:
        choice = choice.lower().strip()
        if not is_finale_ready(hero):
            return TurnResult("Not Yet", ["The final question has not opened."], hero, kind="finale-locked")
        if choice not in self.world.finale_truths:
            return TurnResult(
                "The Choir Waits",
                ["Some choices require one clear word: " + ", ".join(self.world.finale_truths) + "."],
                hero,
                kind="finale-choice",
            )

        roll = self.dice.roll(hero, "focus", 15)
        if roll.success:
            hero.flags["finale_complete"] = True
            hero.quests["silver_door"] = f"Completed: you chose {choice}."
            add_memory(hero, f"The Needle Spire rang with {choice}.")
            body = [
                f"{roll.label()} against difficulty 15.",
                f"The silent bell answers across the miles. Your story closes with {choice} in the air.",
            ]
        else:
            hero.omen += 2
            body = [
                f"{roll.label()} against difficulty 15.",
                "The Choir repeats your answer in a voice too large for one body. Change, then try again.",
            ]
        return TurnResult("The Choir's Question", body, hero, kind="finale", roll=roll)

    def auto_encounter(self, hero: Hero) -> TurnResult:
        scene = self.world.scenes[hero.location]
        enemy = self._scaled_enemy(scene.danger)
        opening = f"A {enemy.name} blocks the way."
        roll = self.dice.roll(hero, "courage", 10 + scene.danger)
        damage = self.dice.between(3, 7) + hero.courage
        body = [opening, f"{roll.label()} against difficulty {roll.difficulty}."]
        if roll.success:
            reward = enemy.reward + scene.danger
            hero.gold += reward
            body.append(f"You drive it back and claim {reward} gold.")
        else:
            taken = enemy.attack + self.dice.between(0, 2)
            hero.hp = max(0, hero.hp - taken)
            hero.omen += 1
            body.append(f"It wounds you for {taken}. Omen rises.")
            if hero.hp <= 0:
                body.extend(self._last_chance(hero, "courage"))
        return TurnResult(f"Encounter: {enemy.name}", body, hero, kind="encounter", roll=roll)

    def handle(self, hero: Hero, command: str, allow_encounter: bool = True) -> list[TurnResult]:
        command = command.strip()
        lower = command.lower()
        if not lower:
            return [self.describe(hero)]
        if lower in {"look", "l"}:
            return [self.describe(hero)]
        if lower in {"help", "?"}:
            return [self.help(hero)]
        if lower in {"inventory", "inv"}:
            return [self.inventory(hero)]
        if lower in {"memory", "mem"}:
            return [self.memory(hero)]
        if lower in {"quest", "quests"}:
            return [self.quests(hero)]
        if lower in {"stats", "status"}:
            return [self.status(hero)]
        if lower in {"profile", "character"}:
            return [self.profile_summary(hero)]
        if lower == "talk":
            return [self.talk(hero)]
        if lower == "rest":
            return [self.rest(hero)]
        if lower.startswith("go "):
            return self.travel(hero, lower[3:], allow_encounter=allow_encounter)
        if lower.startswith("choose "):
            return [self.finale(hero, lower[7:])]
        return [self.freeform(hero, command)]

    def _benefit(self, hero: Hero, command: str, stat: str) -> dict[str, object]:
        lower = command.lower()
        if any(word in lower for word in ["search", "inspect", "study", "read"]):
            item = self.dice.choice(self.world.loot)
            hero.inventory.append(item)
            add_memory(hero, f"You found a {item} at {self.world.scenes[hero.location].title}.")
            return {"item": item, "line": f"You gain: {item}."}
        if any(word in lower for word in ["attack", "fight", "break", "force", "challenge"]):
            gold = self.dice.between(2, 6)
            hero.gold += gold
            return {"gold": gold, "line": f"The obstacle gives way. You gain {gold} gold."}
        if any(word in lower for word in ["cast", "pray", "listen", "sense", "ward"]):
            hero.omen = max(0, hero.omen - 1)
            add_memory(hero, "You learned the local magic has a rhythm, almost like breathing.")
            return {"omen": hero.omen, "line": "The pressure in the air softens."}
        if any(word in lower for word in ["sneak", "hide", "climb", "run", "dodge"]):
            hero.hp = min(hero.max_hp, hero.hp + 2)
            return {"hp": hero.hp, "line": "You move cleanly and get your pulse under control."}
        hero.boost(stat)
        return {"stat": stat, "line": f"Your {stat} improves by 1."}

    def _cost(self, hero: Hero, command: str) -> dict[str, object]:
        scene = self.world.scenes[hero.location]
        damage = max(1, self.dice.between(1, 4) + scene.danger // 2)
        hero.hp = max(0, hero.hp - damage)
        hero.omen += 1
        add_memory(hero, f"At {scene.title}, {command} almost worked.")
        return {"damage": damage, "line": f"You lose {damage} HP. Omen rises."}

    def _last_chance(self, hero: Hero, stat: str) -> list[str]:
        roll = self.dice.roll(hero, stat, 15)
        if roll.success:
            hero.hp = 1
            hero.omen += 1
            return [f"{roll.label()} against difficulty 15. You survive with 1 HP."]
        hero.flags["dead"] = True
        return [f"{roll.label()} against difficulty 15. Your thread snaps."]

    def _scaled_enemy(self, danger: int) -> Enemy:
        enemy = self.dice.choice(self.world.enemies)
        return Enemy(
            name=enemy.name,
            hp=enemy.hp + danger,
            attack=enemy.attack,
            reward=enemy.reward,
            tags=enemy.tags,
        )
