# Contributing to agent-ctxtop

Thanks for helping improve agent-ctxtop. This project is local-first and has zero third-party runtime dependencies; contributions must keep it that way.

## Development setup

```bash
python -m pip install --no-deps -e .
python -m unittest discover -s tests -v
ctxtop doctor
```

Requires Python 3.10 or newer. No API keys, no network access and no third-party packages are needed.

## Ground rules

- Keep `dependencies = []` in pyproject.toml; use the Python standard library only.
- Do not add outbound network calls or telemetry; CI runs a zero-network import gate over `src/ctxtop/`.
- Transcripts and MCP config files are opened read-only; never write to agent log directories.
- No subprocesses by default: configured MCP server commands may only be launched through an explicit `--probe` or `--probe-mcp`.
- Handoff briefs stay 100% local extraction; no LLM calls.
- MCP token estimates without `--probe` are heuristics; keep that clearly labelled in output.
- New behaviour needs tests; run the full suite before opening a PR.

## Adding a parser or dashboard feature

1. Update the relevant module in `src/ctxtop/` (`parsers.py`, `pricing.py`, `mcp_audit.py`, `handoff.py`, `collector.py` or `tui.py`).
2. Add focused unit or integration tests to `tests/test_ctxtop.py`.
3. Update the README, `.ctxtop.toml` defaults and CHANGELOG.md where behaviour or settings change.

## Pull requests

- Keep PRs focused and describe what changed and how you tested it.
- CI must pass on Ubuntu and Windows across Python 3.10, 3.12 and 3.13, plus the zero-network gate.
- Report security issues privately as described in SECURITY.md rather than opening a public issue.
