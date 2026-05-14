from __future__ import annotations

import argparse
import textwrap
from typing import Iterable

from threadbound_app.ai.director import build_director
from threadbound_app.content.loader import load_world
from threadbound_app.engine.dice import Dice
from threadbound_app.engine.game import GameEngine
from threadbound_app.engine.rules import is_finale_ready
from threadbound_app.integrations.forge_bot_bridge import DEFAULT_PROMPT, ForgeBotBridge
from threadbound_app.integrations.openclaw_bridge import OpenClawBridge
from threadbound_app.models import Hero, TurnResult
from threadbound_app.storage.save_store import SaveStore
from threadbound_app.web.server import run_server


WRAP = 78


def wrap(text: str) -> str:
    return "\n".join(textwrap.wrap(text, width=WRAP)) if text else ""


def heading(text: str) -> None:
    print("\n" + "=" * min(len(text), WRAP))
    print(text)
    print("=" * min(len(text), WRAP))


def say(text: str) -> None:
    print(wrap(text))


def prompt(label: str = "> ") -> str:
    try:
        return input(label).strip()
    except (EOFError, KeyboardInterrupt):
        print()
        return "quit"


def print_result(result: TurnResult) -> None:
    heading(result.title)
    for line in result.body:
        say(line)
    if result.choices:
        print("Choices: " + ", ".join(result.choices))


def print_results(results: Iterable[TurnResult]) -> None:
    for result in results:
        print_result(result)


def choose_origin(engine: GameEngine) -> str:
    heading("Choose an origin")
    for key, origin in engine.world.origins.items():
        print(f"{key}. {origin.name} - +1 {origin.stat}, starts with {origin.item}")
    while True:
        choice = prompt("Origin number: ")
        if choice in engine.world.origins:
            return choice
        say("Pick one of the listed origin numbers.")


def status_line(hero: Hero) -> str:
    return (
        f"{hero.name} | {hero.origin} | HP {hero.hp}/{hero.max_hp} | "
        f"gold {hero.gold} | omen {hero.omen} | turn {hero.turn}"
    )


def run_interactive(engine: GameEngine, hero: Hero, store: SaveStore) -> None:
    heading(engine.world.name)
    say(engine.world.tagline)
    print_result(engine.describe(hero))
    print_result(engine.help(hero))

    while True:
        if is_finale_ready(hero):
            say("The finale is open. Type: choose mercy, choose power, or choose freedom.")
        print()
        print(status_line(hero))
        command = prompt("> ")
        lower = command.lower()
        if lower in {"quit", "exit"}:
            say("The thread is tied off for now.")
            return
        if lower == "save":
            store.save(hero)
            say(f"Saved to {store.path}.")
            continue
        if lower == "load":
            loaded = store.load()
            if loaded is None:
                say(f"No save found at {store.path}.")
            else:
                hero = loaded
                say(f"Loaded {store.path}.")
                print_result(engine.describe(hero))
            continue
        print_results(engine.handle(hero, command))
        if hero.flags.get("dead"):
            say("Your current run has ended. Start a new hero to try again.")
            return


def run_demo(engine: GameEngine) -> None:
    hero = engine.new_hero("Demo", "2")
    script = [
        "look",
        "talk",
        "go market",
        "search the charm stall",
        "go library",
        "talk",
        "study the sleeping catalog",
        "stats",
        "memory",
    ]
    heading("Threadbound Demo")
    print_result(engine.describe(hero))
    for command in script:
        print(f"\n> {command}")
        print_results(engine.handle(hero, command, allow_encounter=False))


def build_engine(args: argparse.Namespace) -> GameEngine:
    world = load_world(args.world)
    dice = Dice.from_seed(args.seed)
    director = build_director(args.ai)
    return GameEngine(world=world, dice=dice, director=director)


def run_forge_bot(args: argparse.Namespace) -> None:
    bridge = ForgeBotBridge(
        root=args.forge_root,
        prompt=args.forge_prompt,
        limit_files=args.forge_limit_files,
        use_ai=args.forge_ai,
    )
    if args.forge == "inspect":
        report = bridge.inspect()
    elif args.forge == "fix":
        report = bridge.fix(apply_changes=True)
    else:
        report = bridge.fix(apply_changes=False, include_diff=True)
    print(bridge.render(report, json_output=args.forge_json))


def run_openclaw(args: argparse.Namespace) -> None:
    bridge = OpenClawBridge()
    if args.openclaw == "status":
        payload = bridge.status()
    else:
        payload = bridge.run(["--help"]).to_dict()
    if args.openclaw_json:
        print(json_dumps(payload))
        return
    if args.openclaw == "status":
        metadata = payload["metadata"]
        heading("OpenClaw")
        say(f"{metadata.get('name')} {metadata.get('version')} | {metadata.get('license')}")
        say(f"Vendored at: {payload['root']}")
        say(f"Files: {payload['file_count']} | Size: {payload['size_bytes'] // 1024 // 1024} MB")
        say(f"Node: {payload.get('node_version') or 'missing'} | pnpm: {payload.get('pnpm_version') or 'missing'}")
        say(f"Runnable: {'yes' if payload['runnable'] else 'no'}")
        for note in payload["runtime_notes"]:
            say(f"- {note}")
    else:
        heading("OpenClaw Help")
        print(payload.get("stdout") or payload.get("stderr") or payload.get("reason") or "No output.")


def json_dumps(payload: object) -> str:
    import json

    return json.dumps(payload, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Play Threadbound, a clean-room Python text RPG app.")
    parser.add_argument("--demo", action="store_true", help="run a short non-interactive demo")
    parser.add_argument("--seed", type=int, help="set a deterministic random seed")
    parser.add_argument("--load", action="store_true", help="load the configured save file")
    parser.add_argument("--save-path", default="threadbound_save.json", help="save file path")
    parser.add_argument("--world", help="path to a custom world JSON file")
    parser.add_argument("--ai", choices=["local", "openai-compatible"], help="story director provider")
    parser.add_argument("--web", action="store_true", help="run the browser app")
    parser.add_argument("--host", default="127.0.0.1", help="web host")
    parser.add_argument("--port", type=int, default=8765, help="web port")
    parser.add_argument("--forge", choices=["inspect", "fix", "diff"], help="run the integrated Forge Bot tooling")
    parser.add_argument("--forge-root", default=".", help="workspace root for Forge Bot")
    parser.add_argument("--forge-prompt", default=DEFAULT_PROMPT, help="goal prompt for Forge Bot")
    parser.add_argument("--forge-limit-files", type=int, default=12, help="maximum ranked files in Forge Bot reports")
    parser.add_argument("--forge-json", action="store_true", help="print Forge Bot output as JSON")
    parser.add_argument("--forge-ai", action="store_true", help="allow Forge Bot to call its configured AI endpoint")
    parser.add_argument("--openclaw", choices=["status", "help"], help="inspect or invoke the vendored OpenClaw integration")
    parser.add_argument("--openclaw-json", action="store_true", help="print OpenClaw integration output as JSON")
    args = parser.parse_args()

    if args.forge:
        run_forge_bot(args)
        return
    if args.openclaw:
        run_openclaw(args)
        return

    engine = build_engine(args)
    store = SaveStore(args.save_path)

    if args.web:
        run_server(engine=engine, store=store, host=args.host, port=args.port)
        return
    if args.demo:
        run_demo(engine)
        return
    if args.load:
        hero = store.load()
        if hero is None:
            say(f"No save found at {store.path}.")
            return
    else:
        heading(engine.world.name)
        name = prompt("Hero name: ")
        origin = choose_origin(engine)
        hero = engine.new_hero(name, origin)
    run_interactive(engine, hero, store)
