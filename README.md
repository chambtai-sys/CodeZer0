# CodeZer0

```
   ______          __     ______
  / ____/___  ____/ /__  /_  /__  _____
 / /   / __ \/ __  / _ \  / / _ \/ ___/ __ \
/ /___/ /_/ / /_/ /  __/ / /  __/ /  / /_/ /
\____/\____/\__,_/\___/ /___\___/_/   \____/
```

**The coding agent from zero.** A small, provider-agnostic coding agent CLI
written in pure Python (standard library only — zero dependencies). It reads
your code, edits files, runs commands, and shows its work, with approvals
where they matter and a read-only plan mode when you just want to think.

CodeZer0 is an original implementation inspired by three excellent agents:

- **[Pi](https://github.com/earendil-works/pi)** — radical minimalism: a
  small core, four core tools (`read`, `write`, `edit`, `bash`), a tiny
  system prompt, JSONL sessions.
- **[OpenCode](https://opencode.ai)** — provider-agnostic: any
  OpenAI-compatible endpoint, including local models; Plan vs Build modes;
  `AGENTS.md` project context; sessions.
- **[Codex](https://github.com/openai/codex)** — approval-gated shell
  execution, sandbox levels, clear diffs, headless one-shot mode for CI.

No code was copied from any of them; the design lessons were.

## Trailer

[![Watch the trailer](docs/trailer-poster.jpg)](docs/trailer.mp4)

*Click the poster to watch — 36 seconds — zero dependencies, from zero.*

## Features

- **Any model, anywhere** — OpenAI, OpenRouter, Ollama, LM Studio, vLLM,
  llama.cpp: anything speaking `/chat/completions` with tool calls.
- **Four core tools + two** — `read`, `write`, `edit`, `bash`, plus `grep`
  and `list_files`. Paths are confined to the workspace root.
- **Plan / Build modes** — plan is strictly read-only; build can act.
- **Approvals & sandbox** — `read-only`, `workspace-write`, `full-access`;
  writes and shell commands ask first unless you say `--yes`.
- **Sessions** — append-only JSONL under `~/.codezer0/sessions`, resumable
  with `--continue` / `--session <id>`.
- **Project context** — `AGENTS.md` (or `CODEZER0.md`) is loaded
  automatically; `@path/to/file` inlines a file into your prompt.
- **Offline demo** — `--demo` runs a scripted fake model through the real
  agent loop and real tools. No API key, no network.
- **Zero dependencies** — Python 3.11+ standard library only.

## Install

```bash
# pipx (recommended)
pipx install git+https://github.com/chambtai-sys/CodeZer0.git

# or pip
pip install git+https://github.com/chambtai-sys/CodeZer0.git

# or from a clone
git clone https://github.com/chambtai-sys/CodeZer0.git
cd CodeZer0
pip install -e .
```

No install at all also works: `python -m codezer0` from the repo root.

## Quickstart

Try it offline first — the demo lists your workspace, writes a small Python
program, edits it, and runs it:

```bash
codezer0 --demo run "show me what you can do"
```

Then point it at a real model:

```bash
export CODEZER0_API_KEY="sk-..."          # or OPENAI_API_KEY
codezer0                                  # interactive REPL
codezer0 "fix the failing test in tests/test_tools.py"
codezer0 run --plan "how would you add caching to this codebase?"
codezer0 doctor                           # check your setup
```

### Provider examples

```bash
# OpenAI (default endpoint)
export CODEZER0_API_KEY="sk-..."
export CODEZER0_MODEL="gpt-4o-mini"

# OpenRouter
export CODEZER0_BASE_URL="https://openrouter.ai/api/v1"
export CODEZER0_API_KEY="sk-or-..."
export CODEZER0_MODEL="anthropic/claude-sonnet-4"

# Ollama (local, no key needed) — use a tool-calling model
export CODEZER0_BASE_URL="http://localhost:11434/v1"
export CODEZER0_MODEL="qwen2.5-coder"

# LM Studio (local, no key needed)
export CODEZER0_BASE_URL="http://localhost:1234/v1"
export CODEZER0_MODEL="local-model"
```

## Modes, approvals, sandbox

| Setting | Effect |
| --- | --- |
| `--build` (default) | All tools available. Writes/bash ask for approval. |
| `--plan` | Read-only tools only (`read`, `grep`, `list_files`). The model explores and proposes a plan. |
| `--sandbox read-only` | Like plan mode, enforced at the tool layer. |
| `--sandbox workspace-write` (default) | Writes confined to the workspace; approvals on. |
| `--sandbox full-access` | No path confinement, no approvals. You are the sandbox now. |
| `--yes` | Approve write/edit/bash without asking (CI, scripts). |

In non-interactive runs without `--yes`, actions that need approval are
denied and the model is told why — nothing hangs waiting for input.

## Tools

| Tool | What it does |
| --- | --- |
| `read` | Read a file with line numbers (`offset`/`limit` for large files) |
| `write` | Write a whole file, returns a unified diff |
| `edit` | Exact-string replace; `old_text` must occur exactly once |
| `bash` | Run a shell command in the workspace (timeout, truncated output) |
| `grep` | Regex search over the workspace |
| `list_files` | Recursive file listing (skips `.git`, caches, `node_modules`) |

## REPL

```
codezer0> explain @codezer0/agent.py
codezer0> /plan
codezer0> how would you add streaming?
codezer0> /build
codezer0> do it
```

Slash commands: `/help`, `/plan`, `/build`, `/model [name]`, `/clear`,
`/sessions`, `/exit`.

## Sessions

Every conversation is appended to `~/.codezer0/sessions/<id>.jsonl`
(override the home with `CODEZER0_HOME`). Resume with:

```bash
codezer0 --continue            # latest session
codezer0 --session 20261217    # by id or unique prefix
codezer0 sessions              # list sessions
```

## Configuration

Optional `codezer0.json` in the workspace root. Precedence:
defaults < `codezer0.json` < environment < CLI flags.

```json
{
  "model": "gpt-4o-mini",
  "base_url": "https://api.openai.com/v1",
  "mode": "build",
  "sandbox": "workspace-write",
  "approval": "ask",
  "max_steps": 50
}
```

Environment: `CODEZER0_MODEL`, `CODEZER0_BASE_URL`, `CODEZER0_API_KEY`
(or `OPENAI_API_KEY`), `CODEZER0_MODE`, `CODEZER0_SANDBOX`,
`CODEZER0_APPROVAL`, `CODEZER0_MAX_STEPS`, `CODEZER0_HOME`, `NO_COLOR`.

## Architecture

```
codezer0/
  cli.py       REPL, one-shot runs, doctor, sessions, approvals UI
  agent.py     the loop: model -> tool calls -> results -> model
  client.py    tiny OpenAI-compatible HTTP client (urllib)
  demo.py      scripted offline model for --demo
  tools.py     read / write / edit / bash / grep / list_files
  config.py    defaults < codezer0.json < env < flags
  sessions.py  append-only JSONL sessions
  ui.py        banner, colors, tool activity
```

The model is a protocol (`complete(messages, tools) -> AssistantMessage`),
so the demo model, test fakes, and the real HTTP client are interchangeable.
Tools always return strings; errors are results the model can react to, not
crashes.

## Development

```bash
python -m unittest discover -s tests -v   # stdlib test runner, no deps
python -m codezer0 --demo run "demo"      # offline smoke test
```

## Roadmap

- Streaming responses in the REPL
- MCP client support for extra tools
- Sub-agents / parallel task delegation
- Image input for vision models
- A `codezer0 init` that drafts an `AGENTS.md` for your repo

## Honest limits

- CodeZer0 is only as good as the model behind it; small local models vary
  a lot in tool-calling reliability.
- The sandbox is policy, not an OS-level jail: `bash` runs as you, in your
  workspace. Approvals and plan mode are the guardrails; `--sandbox
  full-access` removes them on purpose.
- No streaming yet — replies arrive whole.
- Context management is simple: long sessions can hit model context limits.
  `/clear` and fresh sessions are the current answer.

## License

MIT — see [LICENSE](LICENSE).
