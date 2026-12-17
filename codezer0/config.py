"""Configuration for CodeZer0.

Precedence, lowest to highest:
    built-in defaults < codezer0.json < environment variables < CLI flags
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"
MODES = ("build", "plan")
SANDBOXES = ("read-only", "workspace-write", "full-access")
APPROVALS = ("ask", "never")


class ConfigError(ValueError):
    """Raised when configuration is present but invalid."""


@dataclass
class Config:
    workspace: Path = field(default_factory=Path.cwd)
    model: str = DEFAULT_MODEL
    base_url: str = DEFAULT_BASE_URL
    api_key: str | None = None
    mode: str = "build"  # build | plan
    sandbox: str = "workspace-write"  # read-only | workspace-write | full-access
    approval: str = "ask"  # ask | never
    max_steps: int = 50
    demo: bool = False
    color: bool = True
    home: Path = field(default_factory=lambda: Path.home() / ".codezer0")

    @property
    def sessions_dir(self) -> Path:
        return self.home / "sessions"

    def validate(self) -> None:
        if self.mode not in MODES:
            raise ConfigError(f"mode must be one of {MODES}, got {self.mode!r}")
        if self.sandbox not in SANDBOXES:
            raise ConfigError(
                f"sandbox must be one of {SANDBOXES}, got {self.sandbox!r}"
            )
        if self.approval not in APPROVALS:
            raise ConfigError(
                f"approval must be one of {APPROVALS}, got {self.approval!r}"
            )
        if self.max_steps < 1:
            raise ConfigError("max_steps must be at least 1")
        if not self.model:
            raise ConfigError("model must not be empty")
        if not self.base_url:
            raise ConfigError("base_url must not be empty")

    @property
    def read_only(self) -> bool:
        """True when nothing may be modified (plan mode or read-only sandbox)."""
        return self.mode == "plan" or self.sandbox == "read-only"


def _apply(cfg: Config, values: dict[str, Any], source: str) -> None:
    for key, value in values.items():
        if value is None:
            continue
        if key in ("model", "base_url", "mode", "sandbox", "approval"):
            setattr(cfg, key, str(value))
        elif key == "max_steps":
            try:
                cfg.max_steps = int(value)
            except (TypeError, ValueError) as exc:
                raise ConfigError(f"{source}: max_steps must be an integer") from exc
        elif key in ("demo", "color"):
            setattr(cfg, key, bool(value))
        # Unknown keys are ignored on purpose: forward compatibility.


def load_config(
    workspace: Path | None = None,
    overrides: dict[str, Any] | None = None,
    env: dict[str, str] | None = None,
) -> Config:
    """Load configuration for ``workspace`` (default: current directory)."""
    env = os.environ if env is None else env
    cfg = Config(workspace=(workspace or Path.cwd()).expanduser().resolve())

    config_file = cfg.workspace / "codezer0.json"
    if config_file.is_file():
        try:
            data = json.loads(config_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ConfigError(f"could not parse {config_file}: {exc}") from exc
        if not isinstance(data, dict):
            raise ConfigError(f"{config_file} must contain a JSON object")
        _apply(cfg, data, str(config_file))

    _apply(
        cfg,
        {
            "model": env.get("CODEZER0_MODEL"),
            "base_url": env.get("CODEZER0_BASE_URL"),
            "mode": env.get("CODEZER0_MODE"),
            "sandbox": env.get("CODEZER0_SANDBOX"),
            "approval": env.get("CODEZER0_APPROVAL"),
            "max_steps": env.get("CODEZER0_MAX_STEPS"),
        },
        "environment",
    )
    cfg.api_key = env.get("CODEZER0_API_KEY") or env.get("OPENAI_API_KEY") or None
    if env.get("CODEZER0_HOME"):
        cfg.home = Path(env["CODEZER0_HOME"]).expanduser()
    if env.get("NO_COLOR"):
        cfg.color = False

    if overrides:
        _apply(cfg, overrides, "command line")
        if overrides.get("api_key"):
            cfg.api_key = str(overrides["api_key"])

    cfg.base_url = cfg.base_url.rstrip("/")
    cfg.validate()
    return cfg
