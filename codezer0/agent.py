"""The agent loop: model -> tool calls -> results -> model, until done."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from .client import Model
from .config import Config
from .sessions import Session
from .tools import ToolContext, execute_tool, tool_schemas

# UI callbacks: (kind, payload) where kind is
# "assistant" (text), "tool" (name, arguments), "tool_result" (name, result)
EventFn = Callable[[str, Any], None]

CONTEXT_FILES = ("AGENTS.md", "CODEZER0.md")
_MAX_CONTEXT_CHARS = 20_000
_MAX_MENTION_CHARS = 20_000
_MENTION_RE = re.compile(r"@([\w./\\-]+)")


def load_project_context(workspace: Path) -> str:
    """AGENTS.md / CODEZER0.md from the workspace root, if present."""
    parts: list[str] = []
    for name in CONTEXT_FILES:
        path = workspace / name
        if path.is_file():
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            parts.append(f"## Project context from {name}\n\n{text[:_MAX_CONTEXT_CHARS]}")
    return "\n\n".join(parts)


def expand_mentions(text: str, workspace: Path) -> str:
    """Inline @path/to/file mentions with the file's contents."""

    def replace(match: re.Match) -> str:
        rel = match.group(1).rstrip(".,;:)")
        candidate = (workspace / rel).resolve()
        root = workspace.resolve()
        if candidate != root and root not in candidate.parents:
            return match.group(0)
        if not candidate.is_file():
            return match.group(0)
        try:
            content = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return match.group(0)
        if len(content) > _MAX_MENTION_CHARS:
            content = content[:_MAX_MENTION_CHARS] + "\n... [truncated]"
        return f"@{rel}:\n```\n{content}\n```"

    return _MENTION_RE.sub(replace, text)


def system_prompt(config: Config) -> str:
    """A deliberately tiny system prompt (the Pi lesson)."""
    mode_line = (
        "You are in PLAN mode: read-only. Explore with read/grep/list_files "
        "and present a concrete plan. Do not attempt to modify anything."
        if config.read_only
        else "You are in BUILD mode: make the change, then verify it "
        "(run the tests or the program) before claiming success."
    )
    prompt = (
        "You are CodeZer0, a coding agent working in a terminal.\n"
        f"Workspace root: {config.workspace}\n"
        f"{mode_line}\n"
        "Rules:\n"
        "- Prefer read/grep/list_files to guessing about the codebase.\n"
        "- edit needs an exact, unique old_text; read the file first.\n"
        "- Keep changes small and focused; match the existing style.\n"
        "- After changing code, verify with bash when a check exists.\n"
        "- Be concise. Show file paths for everything you touch."
    )
    context = load_project_context(config.workspace)
    if context:
        prompt += f"\n\n{context}"
    return prompt


class Agent:
    def __init__(
        self,
        config: Config,
        model: Model,
        tool_context: ToolContext,
        session: Session | None = None,
        on_event: EventFn | None = None,
        history: list[dict[str, Any]] | None = None,
    ) -> None:
        self.config = config
        self.model = model
        self.tool_context = tool_context
        self.session = session
        self.on_event = on_event or (lambda kind, payload: None)
        self.messages: list[dict[str, Any]] = list(history or [])

    def _record(self, message: dict[str, Any]) -> None:
        self.messages.append(message)
        if self.session is not None:
            self.session.record_message(message)

    def clear(self) -> None:
        self.messages = []
        if self.session is not None:
            self.session.record_event("clear")

    def run_turn(self, user_text: str) -> str:
        """One user prompt -> final assistant text (tools run in between)."""
        expanded = expand_mentions(user_text, self.config.workspace)
        self._record({"role": "user", "content": expanded})

        for _step in range(self.config.max_steps):
            wire = [
                {"role": "system", "content": system_prompt(self.config)},
                *self.messages,
            ]
            reply = self.model.complete(
                wire, tool_schemas(read_only=self.config.read_only)
            )
            self._record(reply.to_openai())
            if reply.content:
                self.on_event("assistant", reply.content)
            if not reply.tool_calls:
                return reply.content
            for call in reply.tool_calls:
                self.on_event("tool", (call.name, call.arguments))
                result = execute_tool(self.tool_context, call.name, call.arguments)
                self.on_event("tool_result", (call.name, result))
                self._record(
                    {
                        "role": "tool",
                        "tool_call_id": call.id,
                        "content": result,
                    }
                )
        return (
            f"Stopped after {self.config.max_steps} steps without a final "
            "answer. Raise --max-steps or split the task."
        )
