from __future__ import annotations

from threadbound_app.ai.base import StoryContext


class LocalStoryDirector:
    """Offline narrative director using deterministic templates."""

    def system_name(self) -> str:
        return "local-procedural"

    def scene_intro(self, context: StoryContext) -> list[str]:
        npc = context.world.npcs.get(context.scene.key)
        lines = [context.scene.description]
        if npc:
            lines.append(f"Nearby: {npc.name}, {npc.role}.")
        if context.hero.memory:
            lines.append(f"The latest memory tugging at you: {context.hero.memory[-1]}")
        lines.append("Exits: " + ", ".join(context.scene.exits))
        return lines

    def action_result(self, context: StoryContext) -> list[str]:
        roll_line = ""
        if context.roll is not None:
            roll_line = (
                f"{context.roll.label()} against difficulty "
                f"{context.roll.difficulty}."
            )
        if context.outcome == "success":
            return [
                f"You try to {context.command}. {roll_line}",
                "The attempt works, though the world remembers the shape of it.",
            ]
        if context.outcome == "failure":
            return [
                f"You try to {context.command}. {roll_line}",
                "It goes sideways, but failure leaves a useful mark in the story.",
            ]
        return [f"You try to {context.command}. {roll_line}".strip()]
