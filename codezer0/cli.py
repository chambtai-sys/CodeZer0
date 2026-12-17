"""Command-line interface: REPL, one-shot runs, doctor, sessions."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path
from typing import Any

from . import __version__
from .agent import Agent
from .client import Model, ModelError, OpenAIClient
from .config import Config, ConfigError, load_config
from .demo import DemoModel
from .sessions import Session, find_session, latest_session, list_sessions
from .tools import ToolContext
from .ui import UI

HELP_TEXT = """\
Slash commands:
  /help            show this help
  /plan            switch to plan mode (read-only)
  /build           switch to build mode (can edit and run commands)
  /model [name]    show or set the model for this session
  /clear           clear conversation context
  /sessions        list saved sessions
  /exit            quit (also /quit, Ctrl-D)

Tips:
  @path/to/file    inline a file's contents into your prompt
  AGENTS.md        project instructions, loaded automatically
"""


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("-C", "--workspace", help="workspace root (default: cwd)")
    parser.add_argument("--model", help="model name (env: CODEZER0_MODEL)")
    parser.add_argument("--base-url", help="OpenAI-compatible base URL (env: CODEZER0_BASE_URL)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="plan mode: read-only")
    mode.add_argument("--build", action="store_true", help="build mode (default)")
    parser.add_argument(
        "--sandbox",
        choices=["read-only", "workspace-write", "full-access"],
        help="sandbox level (default: workspace-write)",
    )
    parser.add_argument("--yes", action="store_true", help="approve write/edit/bash without asking")
    parser.add_argument("--demo", action="store_true", help="offline scripted demo model, no API key needed")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI colors")
    parser.add_argument("--max-steps", type=int, help="max model/tool steps per turn (default 50)")
    parser.add_argument("--continue", dest="continue_session", action="store_true", help="resume the latest session")
    parser.add_argument("--session", help="resume a session by id (or unique prefix)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codezer0",
        description="CodeZer0 — the coding agent from zero. "
        "Run with no prompt for the interactive REPL.",
    )
    parser.add_argument("--version", action="version", version=f"codezer0 {__version__}")
    _add_common(parser)
    parser.add_argument("prompt", nargs="*", help="one-shot prompt (omit for REPL)")
    return parser


def _overrides(args: argparse.Namespace) -> dict[str, Any]:
    overrides: dict[str, Any] = {
        "model": args.model,
        "base_url": args.base_url,
        "sandbox": args.sandbox,
        "max_steps": args.max_steps,
    }
    if args.plan:
        overrides["mode"] = "plan"
    elif args.build:
        overrides["mode"] = "build"
    if args.yes:
        overrides["approval"] = "never"
    if args.demo:
        overrides["demo"] = True
        # The demo script only touches codezer0-demo/ and runs it; approve it
        # so the offline tour works non-interactively too.
        overrides.setdefault("approval", "never")
        if not args.sandbox:
            overrides["sandbox"] = "workspace-write"
    if args.no_color:
        overrides["color"] = False
    return {k: v for k, v in overrides.items() if v is not None}


def _make_model(config: Config) -> Model:
    if config.demo:
        return DemoModel()
    return OpenAIClient(config.base_url, config.model, config.api_key)


def _approver(ui: UI, interactive: bool):
    if not interactive:
        return None

    def approve(action: str, detail: str) -> bool:
        ui.info(f"  approval needed: {action} — {detail}")
        try:
            answer = input("  allow? [y/N] ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        return answer in ("y", "yes")

    return approve


def _make_agent(
    config: Config,
    ui: UI,
    interactive: bool,
    session: Session | None,
    history: list[dict[str, Any]] | None = None,
    quiet_tools: bool = False,
) -> Agent:
    def on_event(kind: str, payload: Any) -> None:
        if kind == "tool" and not quiet_tools:
            ui.tool_call(payload[0], payload[1])
        elif kind == "tool_result" and not quiet_tools:
            ui.tool_result(payload[0], payload[1])

    return Agent(
        config=config,
        model=_make_model(config),
        tool_context=ToolContext(config, approve=_approver(ui, interactive)),
        session=session,
        on_event=on_event,
        history=history,
    )


def _resolve_session(
    config: Config, args: argparse.Namespace, ui: UI
) -> tuple[Session, list[dict[str, Any]]]:
    if args.session or args.continue_session:
        session = (
            find_session(config.sessions_dir, args.session)
            if args.session
            else latest_session(config.sessions_dir)
        )
        if session is None:
            ui.error("No matching session found; starting a new one.")
        else:
            history = session.load_messages()
            ui.info(f"Resumed session {session.id} ({len(history)} messages)")
            return session, history
    model_name = "demo" if config.demo else config.model
    return Session.create(config.sessions_dir, config.workspace, model_name), []


def _check_credentials(config: Config, ui: UI) -> bool:
    if config.demo:
        return True
    if config.api_key:
        return True
    # Local endpoints (Ollama, LM Studio) usually need no key.
    if any(host in config.base_url for host in ("localhost", "127.0.0.1", "[::1]")):
        return True
    ui.error(
        "No API key found. Set CODEZER0_API_KEY (or OPENAI_API_KEY), "
        "point --base-url at a local model (Ollama/LM Studio), "
        "or try the offline tour: codezer0 --demo"
    )
    return False


def run_repl(config: Config, args: argparse.Namespace, ui: UI) -> int:
    if not _check_credentials(config, ui):
        return 2
    session, history = _resolve_session(config, args, ui)
    agent = _make_agent(config, ui, interactive=True, session=session, history=history)
    ui.banner(
        f"{config.mode} mode · sandbox {config.sandbox} · "
        f"{'demo model' if config.demo else config.model} · {config.workspace}"
    )
    ui.info("Type /help for commands, /exit to quit.")
    while True:
        try:
            line = input("codezer0> " if not ui.color else "\033[36;1mcodezer0>\033[0m ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        text = line.strip()
        if not text:
            continue
        if text.startswith("/"):
            if _slash(text, config, agent, ui):
                return 0
            continue
        try:
            answer = agent.run_turn(text)
        except ModelError as exc:
            ui.error(f"Model error: {exc}")
            continue
        if answer:
            print()
            ui.assistant(answer)
            print()


def _slash(text: str, config: Config, agent: Agent, ui: UI) -> bool:
    """Handle a slash command. Returns True when the REPL should exit."""
    parts = text.split(maxsplit=1)
    command = parts[0].lower()
    argument = parts[1].strip() if len(parts) > 1 else ""
    if command in ("/exit", "/quit"):
        return True
    if command == "/help":
        print(HELP_TEXT)
    elif command == "/plan":
        config.mode = "plan"
        ui.info("Plan mode: read-only. I will explore and propose, not modify.")
    elif command == "/build":
        config.mode = "build"
        ui.info("Build mode: I can edit files and run commands (with approval).")
    elif command == "/model":
        if argument:
            config.model = argument
            agent.model = _make_model(config)
            ui.info(f"Model set to {argument}")
        else:
            ui.info(f"Model: {'demo' if config.demo else config.model} @ {config.base_url}")
    elif command == "/clear":
        agent.clear()
        ui.info("Context cleared.")
    elif command == "/sessions":
        _print_sessions(config, ui)
    else:
        ui.error(f"Unknown command {command}. Try /help.")
    return False


def _print_sessions(config: Config, ui: UI) -> None:
    infos = list_sessions(config.sessions_dir)
    if not infos:
        ui.info(f"No sessions yet in {config.sessions_dir}")
        return
    for info in infos[:20]:
        preview = info.preview.replace("\n", " ")
        print(f"{info.id}  {info.messages:3} msgs  {info.model or '-':20}  {preview}")


def run_once(config: Config, args: argparse.Namespace, ui: UI, prompt: str) -> int:
    if not _check_credentials(config, ui):
        return 2
    interactive = sys.stdin.isatty() and sys.stdout.isatty()
    session, history = _resolve_session(config, args, ui)
    agent = _make_agent(config, ui, interactive=interactive, session=session, history=history)
    try:
        answer = agent.run_turn(prompt)
    except ModelError as exc:
        ui.error(f"Model error: {exc}")
        return 1
    if answer:
        print()
        ui.assistant(answer)
    return 0


def run_doctor(config: Config, ui: UI) -> int:
    checks: list[tuple[str, str, str]] = []  # status, name, detail

    version = sys.version_info
    checks.append(
        (
            "PASS" if version >= (3, 11) else "FAIL",
            "python",
            f"{version.major}.{version.minor}.{version.micro} (need >= 3.11)",
        )
    )
    workspace = config.workspace
    if workspace.is_dir():
        writable = _is_writable(workspace)
        checks.append(
            ("PASS" if writable else "WARN", "workspace", f"{workspace} ({'writable' if writable else 'not writable'})")
        )
    else:
        checks.append(("FAIL", "workspace", f"{workspace} does not exist"))

    config_file = workspace / "codezer0.json"
    checks.append(
        ("PASS", "config", f"{config_file} loaded" if config_file.is_file() else "no codezer0.json (defaults + env)")
    )
    checks.append(("PASS", "mode/sandbox", f"{config.mode} / {config.sandbox} / approval {config.approval}"))
    checks.append(("PASS", "model", "demo (offline)" if config.demo else f"{config.model} @ {config.base_url}"))

    if config.demo:
        checks.append(("PASS", "api key", "not needed in demo mode"))
        checks.append(("PASS", "endpoint", "skipped in demo mode"))
    elif config.api_key:
        checks.append(("PASS", "api key", "present (CODEZER0_API_KEY/OPENAI_API_KEY)"))
        ok, detail = OpenAIClient(config.base_url, config.model, config.api_key).ping()
        checks.append(("PASS" if ok else "FAIL", "endpoint", f"{config.base_url} -> {detail}"))
    else:
        local = any(h in config.base_url for h in ("localhost", "127.0.0.1", "[::1]"))
        checks.append(
            (
                "WARN" if local else "FAIL",
                "api key",
                "missing; local endpoints usually work without one"
                if local
                else "missing — set CODEZER0_API_KEY or use --demo",
            )
        )
        if local:
            ok, detail = OpenAIClient(config.base_url, config.model).ping()
            checks.append(("PASS" if ok else "WARN", "endpoint", f"{config.base_url} -> {detail}"))
        else:
            checks.append(("WARN", "endpoint", "skipped (no API key)"))

    git = shutil.which("git")
    checks.append(("PASS" if git else "WARN", "git", git or "not found (optional, recommended)"))
    context = [name for name in ("AGENTS.md", "CODEZER0.md") if (workspace / name).is_file()]
    checks.append(("PASS", "project context", ", ".join(context) if context else "no AGENTS.md/CODEZER0.md"))
    checks.append(("PASS", "sessions", str(config.sessions_dir)))

    ui.banner("doctor")
    failed = False
    for status, name, detail in checks:
        failed = failed or status == "FAIL"
        print(f"[{status}] {name:16} {detail}")
    print()
    print("All good." if not failed else "Some checks failed — see above.")
    return 1 if failed else 0


def _is_writable(path: Path) -> bool:
    try:
        probe = path / ".codezer0-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


_VALUE_FLAGS = {
    "-C", "--workspace", "--model", "--base-url", "--sandbox",
    "--max-steps", "--session",
}


def _extract_subcommand(argv: list[str]) -> tuple[str | None, list[str]]:
    """Find run/doctor/sessions even when flags precede it.

    `codezer0 --demo doctor` and `codezer0 doctor --demo` both work.
    Only the first positional token can be a subcommand, so a prompt like
    `codezer0 "doctor the build"` is never mistaken for one... unless the
    prompt literally starts with the word, in which case use `run`.
    """
    i = 0
    while i < len(argv):
        token = argv[i]
        if token in _VALUE_FLAGS:
            i += 2
            continue
        if token.startswith("-"):
            i += 1
            continue
        if token in ("run", "doctor", "sessions"):
            return token, argv[:i] + argv[i + 1 :]
        return None, argv
    return None, argv


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    subcommand, argv = _extract_subcommand(argv)

    parser = build_parser()
    args = parser.parse_args(argv)
    workspace = Path(args.workspace).expanduser() if args.workspace else Path.cwd()
    try:
        config = load_config(workspace=workspace, overrides=_overrides(args))
    except ConfigError as exc:
        print(f"codezer0: config error: {exc}", file=sys.stderr)
        return 2
    ui = UI(color=config.color)

    if subcommand == "doctor":
        return run_doctor(config, ui)
    if subcommand == "sessions":
        _print_sessions(config, ui)
        return 0

    prompt = " ".join(args.prompt).strip()
    if subcommand == "run" and not prompt:
        ui.error('usage: codezer0 run "your prompt"')
        return 2
    if prompt:
        return run_once(config, args, ui, prompt)
    return run_repl(config, args, ui)


if __name__ == "__main__":
    raise SystemExit(main())
