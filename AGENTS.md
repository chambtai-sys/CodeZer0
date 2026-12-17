# CodeZer0 — agent notes

- Python 3.11+, standard library only. Never add runtime dependencies.
- Run tests with `python -m unittest discover -s tests -v`.
- Smoke test offline with `python -m codezer0 --demo run "demo"`.
- Tools return strings; errors are results, not exceptions escaping the loop.
- Keep the system prompt in `codezer0/agent.py` tiny.
- Safety: workspace confinement and approvals are defaults, not options to
  quietly weaken.
