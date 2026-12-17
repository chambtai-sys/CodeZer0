"""Append-only JSONL sessions under ~/.codezer0/sessions (or CODEZER0_HOME).

One file per session, one JSON object per line:
    {"type": "session", "id": ..., "created": ..., "workspace": ..., "model": ...}
    {"type": "message", "message": {<OpenAI-format message>}}
    {"type": "event", "event": "clear"}

Append-only means a crash never corrupts history, and resuming is just
reading the message lines back.
"""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def new_session_id() -> str:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{secrets.token_hex(3)}"


@dataclass
class SessionInfo:
    id: str
    path: Path
    created: str = ""
    workspace: str = ""
    model: str = ""
    messages: int = 0
    preview: str = ""


class Session:
    def __init__(self, path: Path, session_id: str) -> None:
        self.path = path
        self.id = session_id

    @classmethod
    def create(cls, sessions_dir: Path, workspace: Path, model: str) -> "Session":
        sessions_dir.mkdir(parents=True, exist_ok=True)
        session_id = new_session_id()
        session = cls(sessions_dir / f"{session_id}.jsonl", session_id)
        session._append(
            {
                "type": "session",
                "id": session_id,
                "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "workspace": str(workspace),
                "model": model,
            }
        )
        return session

    @classmethod
    def open(cls, path: Path) -> "Session":
        return cls(path, path.stem)

    def _append(self, record: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def record_message(self, message: dict[str, Any]) -> None:
        self._append({"type": "message", "message": message})

    def record_event(self, event: str) -> None:
        self._append({"type": "event", "event": event})

    def load_messages(self) -> list[dict[str, Any]]:
        """Replay the file. A 'clear' event drops everything before it."""
        messages: list[dict[str, Any]] = []
        if not self.path.is_file():
            return messages
        for line in self.path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue  # tolerate a torn last line
            if record.get("type") == "message" and isinstance(
                record.get("message"), dict
            ):
                messages.append(record["message"])
            elif record.get("type") == "event" and record.get("event") == "clear":
                messages = []
        return messages


def list_sessions(sessions_dir: Path) -> list[SessionInfo]:
    if not sessions_dir.is_dir():
        return []
    infos: list[SessionInfo] = []
    for path in sorted(
        sessions_dir.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True
    ):
        info = SessionInfo(id=path.stem, path=path)
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            lines = []
        for line in lines:
            try:
                record = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                continue
            if record.get("type") == "session":
                info.created = str(record.get("created", ""))
                info.workspace = str(record.get("workspace", ""))
                info.model = str(record.get("model", ""))
            elif record.get("type") == "message":
                info.messages += 1
                msg = record.get("message") or {}
                if not info.preview and msg.get("role") == "user":
                    info.preview = str(msg.get("content") or "")[:80]
        infos.append(info)
    return infos


def find_session(sessions_dir: Path, wanted: str) -> Session | None:
    """Exact id, or a unique id prefix."""
    exact = sessions_dir / f"{wanted}.jsonl"
    if exact.is_file():
        return Session.open(exact)
    matches = [
        info for info in list_sessions(sessions_dir) if info.id.startswith(wanted)
    ]
    if len(matches) == 1:
        return Session.open(matches[0].path)
    return None


def latest_session(sessions_dir: Path) -> Session | None:
    infos = list_sessions(sessions_dir)
    return Session.open(infos[0].path) if infos else None
