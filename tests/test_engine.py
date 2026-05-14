from __future__ import annotations

import unittest

from threadbound_app.engine.dice import Dice
from threadbound_app.engine.game import GameEngine


class GameEngineTest(unittest.TestCase):
    def make_engine(self) -> GameEngine:
        return GameEngine(dice=Dice.from_seed(7))

    def test_new_hero_applies_origin_bonus(self) -> None:
        engine = self.make_engine()
        hero = engine.new_hero("Ada", "2")
        self.assertEqual(hero.name, "Ada")
        self.assertEqual(hero.origin, "Ink Seer")
        self.assertEqual(hero.wit, 2)
        self.assertIn("blackglass quill", hero.inventory)

    def test_travel_changes_location(self) -> None:
        engine = self.make_engine()
        hero = engine.new_hero("Ada", "1")
        results = engine.handle(hero, "go market", allow_encounter=False)
        self.assertEqual(hero.location, "market")
        self.assertEqual(results[-1].title, "Brindlehook Market")

    def test_freeform_changes_state(self) -> None:
        engine = self.make_engine()
        hero = engine.new_hero("Ada", "2")
        before_turn = hero.turn
        result = engine.handle(hero, "search the charm stall", allow_encounter=False)[0]
        self.assertEqual(hero.turn, before_turn + 1)
        self.assertIn(result.kind, {"action-success", "action-failure"})


if __name__ == "__main__":
    unittest.main()
