"""Terminal presentation: banner, colors, tool activity lines."""

from __future__ import annotations

import json
import sys
from typing import Any

BANNER = r"""
   ______          __     ______
  / ____/___  ____/ /__  /_  /__  _____
 / /   / __ \/ __  / _ \  / / _ \/ ___/ __ \
/ /___/ /_/ / /_/ /  __/ / /  __/ /  / /_/ /
\____/\____/\__,_/\___/ /___\___/_/   \____/
"""

TAGLINE = "CodeZer0 — the coding agent from zero"


class UI:
    def __init__(self, color: bool = True) -> None:
        self.color = color and sys.stdout.isatty()

    def _paint(self, text: str, code: str) -> str:
        return f"\033[{code}m{text}\033[0m" if self.color else text

    def banner(self, subtitle: str = "") -> None:
        print(self._paint(BANNER.rstrip("\n"), "36;1"))
        print(self._paint(f"  {TAGLINE}", "36"))
        if subtitle:
            print(self._paint(f"  {subtitle}", "2"))
        print()

    def info(self, text: str) -> None:
        print(self._paint(text, "2"))

    def error(self, text: str) -> None:
        print(self._paint(text, "31;1"), file=sys.stderr)

    def tool_call(self, name: str, arguments: dict[str, Any]) -> None:
        summary = _summarize_args(name, arguments)
        print(self._paint(f"  ⚙ {name}", "33;1") + (f" {summary}" if summary else ""))

    def tool_result(self, name: str, result: str) -> None:
        lines = result.splitlines()
        preview = lines[:12]
        for line in preview:
            print(self._paint(f"    {line}", "2"))
        if len(lines) > len(preview):
            print(self._paint(f"    ... [{len(lines) - len(preview)} more lines]", "2"))

    def assistant(self, text: str) -> None:
        # Printed by the caller for one-shot mode; in the REPL this is the
        # visible reply. Kept plain so output stays pipe-friendly.
        print(text)


def _summarize_args(name: str, arguments: dict[str, Any]) -> str:
    if name == "bash":
        return str(arguments.get("command", ""))[:120]
    if name in ("read", "write", "edit", "list_files"):
        return str(arguments.get("path", "."))
    if name == "grep":
        return repr(arguments.get("pattern", ""))
    text = json.dumps(arguments, ensure_ascii=False)
    return text[:120]
