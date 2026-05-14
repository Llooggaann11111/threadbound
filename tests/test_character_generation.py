from __future__ import annotations

import unittest

from threadbound_app.engine.dice import Dice
from threadbound_app.engine.game import GameEngine


class CharacterGenerationTest(unittest.TestCase):
    def make_engine(self) -> GameEngine:
        return GameEngine(dice=Dice.from_seed(11))

    def test_random_character_is_seedable_and_playable(self) -> None:
        engine = self.make_engine()
        first = engine.generate_character(seed="lantern", origin_key="2")
        second = engine.generate_character(seed="lantern", origin_key="2")
        self.assertEqual(first.to_payload(), second.to_payload())
        self.assertEqual(first.origin_key, "2")
        self.assertIn("ai-ready", first.quality_tags)
        self.assertGreaterEqual(len(first.suggested_commands), 3)

    def test_custom_character_sanitizes_and_attaches_to_hero(self) -> None:
        engine = self.make_engine()
        profile = engine.custom_character(
            {
                "name": "  Rowan Bell  ",
                "origin_key": "4",
                "stat_focus": "focus",
                "vow": "I will keep the little fires alive.",
                "palette": "copper, moss, moonlight",
            }
        )
        hero = engine.new_hero_from_profile(profile)
        self.assertEqual(hero.name, "Rowan Bell")
        self.assertEqual(hero.origin, "Hearth Witch")
        self.assertEqual(hero.focus, 3)
        self.assertEqual(hero.profile["name"], "Rowan Bell")
        self.assertIn("personal_vow", hero.quests)
        self.assertIn(profile.starting_item, hero.inventory)

    def test_profile_command_reports_attached_character(self) -> None:
        engine = self.make_engine()
        profile = engine.generate_character(seed=3)
        hero = engine.new_hero_from_profile(profile)
        result = engine.handle(hero, "profile")[0]
        self.assertEqual(result.title, "Character Profile")
        self.assertIn(profile.name, result.body[0])


if __name__ == "__main__":
    unittest.main()
