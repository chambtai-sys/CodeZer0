"""The CodeZer0 tool belt: read, write, edit, bash — plus grep and list_files.

Four core tools, Pi-style, with two read-only extras. Every file path is
confined to the workspace root unless the sandbox is ``full-access``.
"""

from __future__ import annotations

import difflib
import fnmatch
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .config import Config

MAX_OUTPUT_CHARS = 30_000
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", ".mypy_cache", ".pytest_cache"}

# Approval callback: (action, detail) -> allowed?
ApprovalFn = Callable[[str, str], bool]

READ_ONLY_TOOLS = ("read", "grep", "list_files")
ALL_TOOLS = ("read", "write", "edit", "bash", "grep", "list_files")


def tool_schemas(read_only: bool = False) -> list[dict[str, Any]]:
    """OpenAI-format tool schemas, filtered for plan / read-only mode."""
    schemas: dict[str, dict[str, Any]] = {
        "read": _schema(
            "read",
            "Read a text file with line numbers. Use offset/limit for large files.",
            {
                "path": {"type": "string", "description": "Path relative to the workspace root"},
                "offset": {"type": "integer", "description": "First line to read (1-based, default 1)"},
                "limit": {"type": "integer", "description": "Maximum lines to read (default 2000)"},
            },
            ["path"],
        ),
        "write": _schema(
            "write",
            "Write a whole file (creates parent directories). Returns a diff.",
            {
                "path": {"type": "string"},
                "content": {"type": "string", "description": "Complete new file content"},
            },
            ["path", "content"],
        ),
        "edit": _schema(
            "edit",
            "Replace an exact string in a file. old_text must occur exactly once.",
            {
                "path": {"type": "string"},
                "old_text": {"type": "string"},
                "new_text": {"type": "string"},
            },
            ["path", "old_text", "new_text"],
        ),
        "bash": _schema(
            "bash",
            "Run a shell command in the workspace root. Returns exit code and output.",
            {
                "command": {"type": "string"},
                "timeout": {"type": "integer", "description": "Seconds, default 120, max 600"},
            },
            ["command"],
        ),
        "grep": _schema(
            "grep",
            "Search file contents with a regular expression.",
            {
                "pattern": {"type": "string"},
                "path": {"type": "string", "description": "Directory or file to search (default '.')"},
                "glob": {"type": "string", "description": "Only search files matching this glob, e.g. '*.py'"},
            },
            ["pattern"],
        ),
        "list_files": _schema(
            "list_files",
            "List files in the workspace (recursive, skipping .git and caches).",
            {
                "path": {"type": "string", "description": "Directory to list (default '.')"},
                "glob": {"type": "string", "description": "Only list files matching this glob"},
            },
            [],
        ),
    }
    names = READ_ONLY_TOOLS if read_only else ALL_TOOLS
    return [schemas[name] for name in names]


def _schema(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                "additionalProperties": False,
            },
        },
    }


@dataclass
class ToolContext:
    config: Config
    approve: ApprovalFn | None = None

    @property
    def workspace(self) -> Path:
        return self.config.workspace

    def needs_approval(self, action: str) -> bool:
        if action not in ("write", "edit", "bash"):
            return False
        if self.config.approval == "never":
            return False
        if self.config.sandbox == "full-access":
            return False
        return True

    def check_approval(self, action: str, detail: str) -> str | None:
        """Return an error string if the action is denied, else None."""
        if not self.needs_approval(action):
            return None
        if self.approve is None:
            return (
                f"Error: {action} needs approval but no approver is available "
                "(non-interactive run). Re-run with --yes to allow it."
            )
        if not self.approve(action, detail):
            return f"Error: user denied approval for {action}."
        return None


class ToolError(Exception):
    pass


def resolve_path(ctx: ToolContext, raw: str) -> Path:
    """Resolve ``raw`` inside the workspace, rejecting escapes.

    Absolute paths are accepted only if they land inside the workspace,
    unless the sandbox is full-access.
    """
    if not raw or not str(raw).strip():
        raise ToolError("path must not be empty")
    candidate = Path(str(raw)).expanduser()
    if not candidate.is_absolute():
        candidate = ctx.workspace / candidate
    resolved = candidate.resolve()
    if ctx.config.sandbox != "full-access":
        root = ctx.workspace.resolve()
        if resolved != root and root not in resolved.parents:
            raise ToolError(f"path escapes the workspace root: {raw}")
    return resolved


def _truncate(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit * 2 // 3]
    tail = text[-limit // 3 :]
    skipped = len(text) - len(head) - len(tail)
    return f"{head}\n... [truncated {skipped} chars] ...\n{tail}"


def _diff(path: Path, old: str, new: str) -> str:
    diff = difflib.unified_diff(
        old.splitlines(keepends=True),
        new.splitlines(keepends=True),
        fromfile=f"a/{path.name}",
        tofile=f"b/{path.name}",
    )
    text = "".join(diff)
    return _truncate(text, 8_000) if text else "(no changes)"


def _read(ctx: ToolContext, args: dict) -> str:
    path = resolve_path(ctx, args.get("path", ""))
    if not path.is_file():
        raise ToolError(f"file not found: {args.get('path')}")
    offset = max(1, int(args.get("offset") or 1))
    limit = max(1, int(args.get("limit") or 2000))
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        raise ToolError(str(exc)) from exc
    chunk = lines[offset - 1 : offset - 1 + limit]
    numbered = "\n".join(f"{offset + i:6}\t{line}" for i, line in enumerate(chunk))
    header = f"{path.relative_to(ctx.workspace) if path.is_relative_to(ctx.workspace) else path} ({len(lines)} lines)"
    if offset - 1 + limit < len(lines):
        numbered += f"\n... [{len(lines) - (offset - 1 + limit)} more lines; use offset]"
    return _truncate(f"{header}\n{numbered}")


def _write(ctx: ToolContext, args: dict) -> str:
    path = resolve_path(ctx, args.get("path", ""))
    content = str(args.get("content", ""))
    denied = ctx.check_approval("write", f"write {path} ({len(content)} chars)")
    if denied:
        return denied
    old = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Wrote {path} ({len(content.encode())} bytes)\n{_diff(path, old, content)}"


def _edit(ctx: ToolContext, args: dict) -> str:
    path = resolve_path(ctx, args.get("path", ""))
    if not path.is_file():
        raise ToolError(f"file not found: {args.get('path')}")
    old_text = str(args.get("old_text", ""))
    new_text = str(args.get("new_text", ""))
    if not old_text:
        raise ToolError("old_text must not be empty")
    denied = ctx.check_approval("edit", f"edit {path}")
    if denied:
        return denied
    content = path.read_text(encoding="utf-8")
    count = content.count(old_text)
    if count == 0:
        raise ToolError(f"old_text not found in {args.get('path')}")
    if count > 1:
        raise ToolError(
            f"old_text occurs {count} times in {args.get('path')}; "
            "include more surrounding context so it is unique"
        )
    updated = content.replace(old_text, new_text, 1)
    path.write_text(updated, encoding="utf-8")
    return f"Edited {path}\n{_diff(path, content, updated)}"


def _bash(ctx: ToolContext, args: dict) -> str:
    command = str(args.get("command", "")).strip()
    if not command:
        raise ToolError("command must not be empty")
    denied = ctx.check_approval("bash", command)
    if denied:
        return denied
    timeout = min(600, max(1, int(args.get("timeout") or 120)))
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=ctx.workspace,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        out = (exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        return f"Error: command timed out after {timeout}s\n{_truncate(out)}"
    parts = [f"$ {command}", f"exit code: {proc.returncode}"]
    if proc.stdout:
        parts.append(f"stdout:\n{proc.stdout.rstrip()}")
    if proc.stderr:
        parts.append(f"stderr:\n{proc.stderr.rstrip()}")
    if not proc.stdout and not proc.stderr:
        parts.append("(no output)")
    return _truncate("\n".join(parts))


def _walk(base: Path):
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for name in sorted(filenames):
            yield Path(dirpath) / name


def _grep(ctx: ToolContext, args: dict) -> str:
    pattern = str(args.get("pattern", ""))
    if not pattern:
        raise ToolError("pattern must not be empty")
    try:
        regex = re.compile(pattern)
    except re.error as exc:
        raise ToolError(f"invalid regex: {exc}") from exc
    base = resolve_path(ctx, args.get("path") or ".")
    glob = args.get("glob")
    files = [base] if base.is_file() else list(_walk(base))
    matches: list[str] = []
    for file in files:
        if glob and not fnmatch.fnmatch(file.name, str(glob)):
            continue
        try:
            text = file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # binary or unreadable
        if "\x00" in text:
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            if regex.search(line):
                rel = file.relative_to(ctx.workspace) if file.is_relative_to(ctx.workspace) else file
                matches.append(f"{rel}:{lineno}:{line.strip()}")
                if len(matches) >= 200:
                    return _truncate("\n".join(matches) + "\n... [stopped at 200 matches]")
    return "\n".join(matches) if matches else f"No matches for {pattern!r}"


def _list_files(ctx: ToolContext, args: dict) -> str:
    base = resolve_path(ctx, args.get("path") or ".")
    if not base.exists():
        raise ToolError(f"path not found: {args.get('path')}")
    glob = args.get("glob")
    entries: list[str] = []
    if base.is_file():
        entries.append(str(base.relative_to(ctx.workspace)))
    else:
        for file in _walk(base):
            if glob and not fnmatch.fnmatch(file.name, str(glob)):
                continue
            rel = file.relative_to(ctx.workspace) if file.is_relative_to(ctx.workspace) else file
            entries.append(str(rel))
            if len(entries) >= 500:
                entries.append("... [stopped at 500 files]")
                break
    return "\n".join(entries) if entries else "(no files)"


_DISPATCH = {
    "read": _read,
    "write": _write,
    "edit": _edit,
    "bash": _bash,
    "grep": _grep,
    "list_files": _list_files,
}


def execute_tool(ctx: ToolContext, name: str, args: dict[str, Any] | None) -> str:
    """Execute one tool call. Always returns a string for the model."""
    args = args or {}
    if ctx.config.read_only and name not in READ_ONLY_TOOLS:
        return (
            f"Error: tool {name!r} is not available in "
            f"{'plan mode' if ctx.config.mode == 'plan' else 'read-only sandbox'}. "
            "Describe the change you would make instead."
        )
    fn = _DISPATCH.get(name)
    if fn is None:
        return f"Error: unknown tool {name!r}. Available: {', '.join(ALL_TOOLS)}"
    try:
        return fn(ctx, args)
    except ToolError as exc:
        return f"Error: {exc}"
    except Exception as exc:  # never crash the loop on a tool bug
        return f"Error: {type(exc).__name__}: {exc}"
