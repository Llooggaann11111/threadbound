from __future__ import annotations

import json
from pathlib import Path

from threadbound_app.models import Hero


class SaveStore:
    def __init__(self, path: str | Path = "threadbound_save.json") -> None:
        self.path = Path(path)

    def save(self, hero: Hero) -> None:
        self.path.write_text(json.dumps(hero.to_dict(), indent=2), encoding="utf-8")

    def load(self) -> Hero | None:
        if not self.path.exists():
            return None
        return Hero.from_dict(json.loads(self.path.read_text(encoding="utf-8")))

    def exists(self) -> bool:
        return self.path.exists()
