# AGENTS.md

## Architecture Summary
agent-ctxtop is a zero-dependency Python 3.10+ local, read-only telemetry dashboard (CLI: `ctxtop`) for AI coding agents. Source lives in `src/ctxtop/`: `models.py` (frozen dataclasses), `config.py` (`.ctxtop.toml` loader with 3.10 TOML fallback), `pricing.py` (offline model catalog, cost, context fill, burn rates), `discovery.py` (process table scan), `parsers.py` (incremental byte-offset parsers for Claude Code, Codex CLI, Gemini CLI), `mcp_audit.py` (MCP config scanner and startup schema token estimator, opt-in live stdio probe), `handoff.py` (Markdown handoff brief exporter), `collector.py` (`SnapshotCollector`), `tui.py` (curses TUI plus plain-text fallback), `cli.py` (argparse entrypoint).

## Build & Verification Commands
- Install editable: python3 -m pip install --no-deps -e .
- Run full test suite: python3 -m unittest discover -s tests -v
- Verify CLI: ctxtop doctor && ctxtop pricing && ctxtop --once

## Engineering Rules
- Keep `dependencies = []` in `pyproject.toml` (Python 3.10+ stdlib only).
- No outbound network code in `src/ctxtop/` (`urllib.request`, `http.client`, `requests.`, `httpx.`, `socket.create_connection`); CI enforces a zero-network gate.
- Open agent transcripts and MCP config files read-only; never mutate user log or config files.
- Guard `import curses` so non-TTY environments and Windows fall back to `render_plain_dashboard()`.
- Never launch a configured MCP server command unless the user explicitly passes `--probe` or `--probe-mcp`.
- Keep incremental parsers incremental: only read bytes appended since the last byte offset, and never advance past a partial trailing line.
