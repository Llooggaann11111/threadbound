from __future__ import annotations

import json
import mimetypes
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from typing import Any
from urllib.parse import unquote

from threadbound_app.characters import CharacterProfile
from threadbound_app.engine.game import GameEngine
from threadbound_app.integrations.forge_bot_bridge import ForgeBotBridge, compact_report
from threadbound_app.integrations.openclaw_bridge import OpenClawBridge
from threadbound_app.models import Hero, TurnResult
from threadbound_app.storage.save_store import SaveStore


@dataclass
class Session:
    engine: GameEngine
    store: SaveStore
    hero: Hero | None = None
    log: list[TurnResult] | None = None

    def __post_init__(self) -> None:
        if self.log is None:
            self.log = []

    def ensure_hero(self) -> Hero:
        if self.hero is None:
            self.hero = self.engine.new_hero("Wanderer", "1")
            self.log = [self.engine.describe(self.hero)]
        return self.hero

    def payload(self, results: list[TurnResult] | None = None) -> dict[str, Any]:
        hero = self.ensure_hero()
        selected = results if results is not None else (self.log or [self.engine.describe(hero)])
        if results:
            self.log = (self.log or []) + results
            self.log = self.log[-40:]
        return {
            "world": {
                "name": self.engine.world.name,
                "tagline": self.engine.world.tagline,
                "origins": {
                    key: {
                        "name": origin.name,
                        "stat": origin.stat,
                        "item": origin.item,
                        "hook": origin.hook,
                    }
                    for key, origin in self.engine.world.origins.items()
                },
                "ai": self.engine.director.system_name(),
            },
            "hero": hero.to_dict(),
            "scene": self.engine.world.scenes[hero.location].__dict__,
            "results": [result.to_payload(self.engine.world) for result in selected],
            "log": [result.to_payload(self.engine.world) for result in (self.log or [])],
        }


def run_server(engine: GameEngine, store: SaveStore, host: str = "127.0.0.1", port: int = 8765) -> None:
    session = Session(engine=engine, store=store)

    class Handler(ThreadboundHandler):
        app_session = session

    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Threadbound running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nThreadbound server stopped.")
    finally:
        server.server_close()


class ThreadboundHandler(BaseHTTPRequestHandler):
    app_session: Session

    def log_message(self, format: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        if self.path == "/" or self.path == "/index.html":
            self._send_static("index.html")
            return
        if self.path.startswith("/static/"):
            self._send_static(unquote(self.path.removeprefix("/static/")))
            return
        if self.path == "/api/state":
            self._send_json(self.app_session.payload())
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        if self.path == "/api/new":
            data = self._read_json()
            if isinstance(data.get("profile"), dict):
                profile = CharacterProfile.from_payload(data["profile"])
                self.app_session.hero = self.app_session.engine.new_hero_from_profile(profile)
            else:
                name = str(data.get("name") or "Wanderer")
                origin = str(data.get("origin") or "1")
                if origin not in self.app_session.engine.world.origins:
                    origin = "1"
                self.app_session.hero = self.app_session.engine.new_hero(name, origin)
            self.app_session.log = [self.app_session.engine.describe(self.app_session.hero)]
            self._send_json(self.app_session.payload())
            return
        if self.path == "/api/character/random":
            data = self._read_json()
            profile = self.app_session.engine.generate_character(
                seed=data.get("seed"),
                origin_key=str(data.get("origin") or data.get("origin_key") or "") or None,
            )
            self._send_json({"profile": profile.to_payload()})
            return
        if self.path == "/api/character/custom":
            data = self._read_json()
            profile = self.app_session.engine.custom_character(data)
            self._send_json({"profile": profile.to_payload()})
            return
        if self.path == "/api/command":
            data = self._read_json()
            hero = self.app_session.ensure_hero()
            command = str(data.get("command") or "look")
            results = self.app_session.engine.handle(hero, command)
            self._send_json(self.app_session.payload(results))
            return
        if self.path == "/api/save":
            hero = self.app_session.ensure_hero()
            self.app_session.store.save(hero)
            result = TurnResult("Saved", [f"Saved to {self.app_session.store.path}."], hero, kind="save")
            self._send_json(self.app_session.payload([result]))
            return
        if self.path == "/api/load":
            loaded = self.app_session.store.load()
            if loaded is None:
                hero = self.app_session.ensure_hero()
                result = TurnResult("No Save", [f"No save found at {self.app_session.store.path}."], hero, kind="load")
                self._send_json(self.app_session.payload([result]))
            else:
                self.app_session.hero = loaded
                self.app_session.log = [self.app_session.engine.describe(loaded)]
                self._send_json(self.app_session.payload())
            return
        if self.path == "/api/forge/inspect":
            report = ForgeBotBridge().inspect()
            self._send_json(compact_report(report))
            return
        if self.path == "/api/forge/diff":
            report = ForgeBotBridge().fix(apply_changes=False, include_diff=True)
            self._send_json(compact_report(report))
            return
        if self.path == "/api/forge/fix":
            report = ForgeBotBridge().fix(apply_changes=True, include_diff=False)
            self._send_json(compact_report(report))
            return
        if self.path == "/api/openclaw/status":
            self._send_json(OpenClawBridge().status())
            return
        if self.path == "/api/openclaw/help":
            self._send_json(OpenClawBridge().run(["--help"]).to_dict())
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except json.JSONDecodeError:
            return {}

    def _send_json(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, name: str) -> None:
        root = resources.files("threadbound_app.web.static")
        path = root.joinpath(name)
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        body = path.read_bytes()
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        if name.endswith(".html"):
            mime = "text/html; charset=utf-8"
        elif name.endswith(".css") or name.endswith(".js"):
            mime += "; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
