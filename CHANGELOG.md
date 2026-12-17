# Changelog

## 0.1.0

- First release.
- Agent loop over any OpenAI-compatible endpoint (OpenAI, OpenRouter,
  Ollama, LM Studio, vLLM, llama.cpp).
- Core tools: `read`, `write`, `edit`, `bash`, plus `grep` and `list_files`,
  all confined to the workspace root by default.
- Plan (read-only) and Build modes; sandbox levels `read-only`,
  `workspace-write`, `full-access`; approval prompts for write/edit/bash.
- Interactive REPL with slash commands, headless one-shot mode for CI.
- Append-only JSONL sessions with `--continue` / `--session` resume.
- `AGENTS.md` / `CODEZER0.md` project context and `@file` mentions.
- Offline `--demo` scripted model that exercises the real tools.
- `codezer0 doctor` setup checks.
- Zero dependencies: Python 3.11+ standard library only.
