from __future__ import annotations

import random
from dataclasses import dataclass

from threadbound_app.models import Hero, RollResult, StatName


@dataclass
class Dice:
    rng: random.Random

    @classmethod
    def from_seed(cls, seed: int | None = None) -> "Dice":
        return cls(random.Random(seed))

    def d(self, sides: int) -> int:
        return self.rng.randint(1, sides)

    def between(self, low: int, high: int) -> int:
        return self.rng.randint(low, high)

    def chance(self, probability: float) -> bool:
        return self.rng.random() < probability

    def choice(self, values):
        return self.rng.choice(values)

    def roll(self, hero: Hero, stat: StatName, difficulty: int) -> RollResult:
        die = self.d(20)
        modifier = hero.stat(stat)
        total = die + modifier
        return RollResult(
            die=die,
            modifier=modifier,
            total=total,
            difficulty=difficulty,
            success=total >= difficulty,
            stat=stat,
        )
