# Threadbound

Threadbound is a clean-room Python text RPG app inspired by solo tabletop
adventures: a procedural game master, d20-style checks, persistent memories,
quests, NPC relationships, travel, combat, and a browser UI.

This project does not copy Everweave code, names, art, private systems, or
proprietary text. It is an original Python app structured so a larger team could
keep expanding it.

## Run

Terminal game:

```bash
python3 threadbound.py
```

Scripted demo:

```bash
python3 threadbound.py --demo --seed 7
```

Browser app:

```bash
python3 threadbound.py --web --port 8765
```

Then open `http://127.0.0.1:8765`.

## Optional AI Provider

The default game uses a local procedural director, so it runs offline. To connect
an OpenAI-compatible chat-completions endpoint, set:

```bash
export THREADBOUND_AI_PROVIDER=openai-compatible
export THREADBOUND_AI_ENDPOINT=https://api.openai.com/v1/chat/completions
export THREADBOUND_AI_MODEL=gpt-4o-mini
export OPENAI_API_KEY=your_key_here
```

If the remote provider fails, the app falls back to the local director.

## Integrated Tooling

Forge Bot is embedded as a Python quality assistant for this workspace:

```bash
python3 threadbound.py --forge inspect
python3 threadbound.py --forge diff
```

OpenClaw is vendored under `threadbound_app/integrations/openclaw_vendor` as a
full MIT-licensed source checkout. Inspect the embedded checkout with:

```bash
python3 threadbound.py --openclaw status
```

This machine has Node available, but the vendored OpenClaw checkout needs pnpm
dependencies and a `dist/` build before its own CLI can launch.

## Project Layout

```text
threadbound_app/
  ai/          AI provider interfaces and directors
  content/     JSON world packs and loader
  engine/      rules, dice, command handling, turn engine
  integrations/ Forge Bot and OpenClaw bridges/vendor trees
  storage/     save-game persistence
  web/         stdlib web server and browser UI assets
tests/         focused engine tests
```

## Scope Note

A meaningful 100,000-line, 300 MB production game is a long-running studio
project, not something worth faking with generated filler. This repo is the
right seed: app-ready, modular, testable, and designed to grow with real content,
AI integrations, multiplayer/session systems, art, and deployment work.
