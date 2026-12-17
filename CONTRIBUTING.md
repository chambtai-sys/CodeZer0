# Contributing to CodeZer0

Thanks for helping build the coding agent from zero.

## Ground rules

- **Zero dependencies.** CodeZer0 runs on the Python 3.11+ standard library
  only. Pull requests that add a runtime dependency will be asked to remove
  it — that constraint is the point.
- **Small core.** Prefer a sharp tool or a clearer prompt over a framework.
  If a feature can live outside the loop, it should.
- **Tests with behavior.** New tools, modes, or config keys need unittest
  coverage. The suite must pass with the stdlib runner:

  ```bash
  python -m unittest discover -s tests -v
  python -m codezer0 --demo run "smoke test"
  ```

- **Safety defaults stay safe.** Anything that writes or executes goes
  through approvals and workspace confinement unless the user explicitly
  opted out (`--yes`, `--sandbox full-access`).

## Development

```bash
git clone https://github.com/chambtai-sys/CodeZer0.git
cd CodeZer0
pip install -e .
codezer0 --demo        # offline REPL tour
codezer0 doctor
```

## Pull requests

- One change per PR, with a short description of the behavior change.
- Update the README and CHANGELOG when user-facing behavior changes.
- Keep the system prompt tiny; every token there is paid on every turn.
