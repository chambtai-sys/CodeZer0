"""The offline demo model: a deterministic scripted fake.

`codezer0 --demo` needs no API key and no network, yet still exercises the
real agent loop and real tools on the real workspace: it lists files, writes
a small Python program, edits it, runs it with bash, and reports back.
In plan mode it sticks to read-only tools, like a real model would have to.
"""

from __future__ import annotations

import sys
from typing import Any

from .client import AssistantMessage, ToolCall

_HELLO_V1 = 'print("hello from CodeZer0 demo")\n'
_HELLO_V2 = (
    "def greet(name: str) -> str:\n"
    '    return f"hello, {name} — from CodeZer0 demo"\n'
    "\n"
    "\n"
    'if __name__ == "__main__":\n'
    '    print(greet("world"))\n'
)


class DemoModel:
    """Scripted model. Stateless: progress is derived from the messages."""

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantMessage:
        available = {
            t.get("function", {}).get("name") for t in tools if isinstance(t, dict)
        }
        # Tool results since the last user message = script step.
        step = 0
        for msg in reversed(messages):
            if msg.get("role") == "user":
                break
            if msg.get("role") == "tool":
                step += 1

        if "write" not in available:
            return self._plan_script(step)
        return self._build_script(step)

    def _call(self, step: int, name: str, arguments: dict) -> AssistantMessage:
        return AssistantMessage(
            content="",
            tool_calls=[ToolCall(id=f"demo-{step}", name=name, arguments=arguments)],
        )

    def _build_script(self, step: int) -> AssistantMessage:
        if step == 0:
            return self._call(step, "list_files", {"path": "."})
        if step == 1:
            return self._call(
                step,
                "write",
                {"path": "codezer0-demo/hello.py", "content": _HELLO_V1},
            )
        if step == 2:
            return self._call(
                step,
                "edit",
                {
                    "path": "codezer0-demo/hello.py",
                    "old_text": _HELLO_V1.strip(),
                    "new_text": _HELLO_V2.strip(),
                },
            )
        if step == 3:
            return self._call(
                step,
                "bash",
                {"command": f'"{sys.executable}" codezer0-demo/hello.py'},
            )
        return AssistantMessage(
            content=(
                "Demo complete. I listed your workspace, wrote "
                "codezer0-demo/hello.py, edited it into a small greet() "
                "function, and ran it — check the bash output above. "
                "That was the scripted offline model; set CODEZER0_API_KEY "
                "(or point CODEZER0_BASE_URL at Ollama/LM Studio) for the "
                "real thing."
            )
        )

    def _plan_script(self, step: int) -> AssistantMessage:
        if step == 0:
            return self._call(step, "list_files", {"path": "."})
        if step == 1:
            return self._call(step, "grep", {"pattern": "TODO|FIXME"})
        return AssistantMessage(
            content=(
                "Demo plan (read-only): I listed the workspace and searched "
                "for TODO/FIXME markers. In build mode I would create "
                "codezer0-demo/hello.py, refine it with edit, and run it "
                "with bash. Switch with /build or drop --plan to let me act."
            )
        )
