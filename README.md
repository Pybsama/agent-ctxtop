<div align="center">

# agent-ctxtop

**A local-first, htop-style live terminal dashboard for AI coding agent context windows, token burn, MCP schema bloat and cost.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![CI](https://github.com/joe-shenouda/agent-ctxtop/actions/workflows/ci.yml/badge.svg)](https://github.com/joe-shenouda/agent-ctxtop/actions/workflows/ci.yml)
[![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/joe-shenouda/agent-ctxtop/badge)](https://securityscorecards.dev/viewer/?uri=github.com/joe-shenouda/agent-ctxtop)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Zero dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen.svg)](#requirements)

![agent-ctxtop live dashboard, MCP bloat audit, handoff brief, pricing catalog and doctor diagnostics](docs/assets/demo.gif)

</div>

---

`ctxtop` (package **agent-ctxtop**) is a local-first, htop-style live terminal dashboard for AI coding agents. It shows every local Claude Code, OpenAI Codex CLI, and Gemini CLI session on your machine: how full each context window is, how many tokens per minute and dollars per hour each session is burning, how much startup overhead your local MCP servers inject into every turn, and a one-key Markdown handoff brief to reset a bloated session.

Pure Python 3.10+ with **zero third-party runtime dependencies** (stdlib only). No API keys, no proxy, no telemetry, no network calls: it reads local transcript files and MCP config files read-only.

## Why

Developers running concurrent agent sessions fly blind against four recurring failure modes:

1. **Silent context degradation.** Sessions drift past 75-85% of the model context window before auto-compaction triggers, causing instruction amnesia and looping edits.
2. **Hidden MCP startup bloat.** Five or six local MCP servers inject 12,000-35,000+ tokens of unused tool JSON schemas into every turn before you type a word.
3. **Runaway token burn.** A stuck agent loop or a massive uncached file read can exhaust rate limits or API budgets in a background terminal tab.
4. **Manual reset friction.** Distilling a bloated 180k-token session into a clean handoff brief for a fresh session is tedious and error-prone by hand.

## Subsystems

| Subsystem | Module | What it does |
| :--- | :--- | :--- |
| Incremental log parsers | `parsers.py` | Extracts usage, turns, attribution, tools, touched files, and errors from Claude, Codex, and Gemini logs. Byte-offset tail cache: 1.5s polls only read newly appended bytes. |
| MCP bloat auditor | `mcp_audit.py` | Scans local JSON and Codex TOML MCP configs and estimates startup tool-schema token cost. Zero-subprocess heuristic by default; opt-in live stdio `tools/list` probe via `--probe`. |
| Pricing and burn engine | `pricing.py` | Offline deterministic math for input/output/cache USD spend, context fill %, tok/min, and $/hr burn rates. |
| Process discovery and TUI | `discovery.py`, `collector.py`, `tui.py` | Detects live agent PIDs (`/proc` on Linux, `ps` on macOS/Linux) and renders an interactive curses dashboard with X-Ray details. Automatic plain-text and JSON fallback for non-TTY pipes and Windows. |
| Handoff exporter | `handoff.py` | Compresses a bloated session into a ~250-token Markdown handoff brief with files, tools, errors, and continuation instructions. 100% local extraction; zero LLM calls. |

## Requirements

- Python 3.10 or newer (3.11+ uses the stdlib `tomllib`; on 3.10 a built-in fallback TOML parser is used).
- A POSIX terminal for the interactive curses TUI. On Windows, or whenever stdout is not a TTY, `ctxtop` automatically renders the plain-text dashboard instead.
- At least one local agent surface: Claude Code (`~/.claude/projects`), OpenAI Codex CLI (`~/.codex/sessions`), or Gemini CLI (`~/.gemini/tmp`).

## Install

From a checkout of this repository:

```bash
python -m pip install --no-deps -e .
```

Or install without editing:

```bash
python -m pip install .
```

Verify the CLI:

```bash
ctxtop --version
ctxtop doctor
```

## Quick start

```bash
# 1. Launch the live TUI (plain-text snapshot when piped or on Windows)
ctxtop

# 2. One deterministic plain-text or JSON telemetry snapshot
ctxtop --once
ctxtop --json

# 3. Audit MCP startup schema bloat (add --probe for a live tools/list JSON-RPC probe)
ctxtop mcp-audit
ctxtop mcp-audit --probe --format json

# 4. Export a compact Markdown handoff brief to .ctxtop/handoffs/
ctxtop handoff                 # top session in the current sort order
ctxtop handoff a1b2c3d4        # session id or unique prefix

# 5. Single-session JSON breakdown, pricing table, path diagnostics
ctxtop inspect a1b2c3d4
ctxtop pricing
ctxtop doctor
```

Most commands accept `--root <dir>` to point at another workspace root (default: the current directory). The root determines where `.ctxtop.toml`, `.mcp.json`, and `.claude/settings.json` are read from, and where `.ctxtop/handoffs/` is written.

## Sample output

`ctxtop --once` with three active sessions (Claude Code, Codex CLI, Gemini CLI) and four MCP servers in `.mcp.json`:

```text
ctxtop v0.1.0 | Active: 3 | Procs: 0 | Burn: 29,471 tok/m ($1.69/hr) | Cost: $0.65 | MCP: 32,840 tok
------------------------------------------------------------------------------------------------------------
ST  AGENT   SESSION          MODEL              CONTEXT FILL           BURN/MIN   COST     ALERTS
------------------------------------------------------------------------------------------------------------
ACT claude  a1b2c3d4-1111-42 claude-sonnet-4-6  [#########-]  90.0%        8,866 $  0.32 CTX_CRITICAL(90%), MCP_BLOAT(32,840tok)
ACT codex   2026-12-18T09-40 gpt-5.3-codex      [######----]  55.0%        6,696 $  0.21 MCP_BLOAT(32,840tok)
ACT gemini  g1               gemini-2.5-pro     [##--------]  15.0%       13,909 $  0.12 MCP_BLOAT(32,840tok)

Top MCP Startup Schema Overhead:
  - github                32 tools  ~14,720 tok  (heuristic) HIGH_BLOAT
  - playwright            24 tools  ~13,920 tok  (heuristic) HIGH_BLOAT
  - filesystem            11 tools  ~ 2,640 tok  (heuristic)
  - postgres               6 tools  ~ 1,560 tok  (heuristic)

Sorted by: context | Snapshot at 2026-12-18T09:25:38+00:00
```

`ctxtop mcp-audit` lists every configured MCP server with its source file, tool count, estimated startup tokens, and how the estimate was produced (`heuristic` or `live_probe`). Add `--format json` for machine-readable output.

## Live TUI

`ctxtop` in a POSIX terminal opens a self-refreshing curses dashboard (default every 1.5 seconds) with color-coded context fill, an X-Ray panel for the selected session, and an MCP audit overlay.

| Key | Action |
| :--- | :--- |
| `j` / `k` or arrow keys | Move the session selection up and down |
| `s` | Cycle sort mode: `context`, `cost`, `burn`, `recent` |
| `h` | Export a Markdown handoff brief for the selected session to `.ctxtop/handoffs/` |
| `m` | Toggle the MCP startup schema bloat audit overlay |
| `r` | Force an immediate refresh |
| `q` | Quit |

The X-Ray panel for the selected session shows the working directory, latest context / window fill, a token attribution split (conversation, tool output, MCP schema), the most-used tools, and the files touched.

## Handoff brief

`ctxtop handoff` writes a compact Markdown brief such as `.ctxtop/handoffs/handoff-claude-a1b2c3d4-1111-42-20261218T092538Z.md` (about 295 estimated tokens instead of the 180,000-token live context):

```markdown
# Session Handoff Brief — `a1b2c3d4-1111-42` (claude)

> Generated by `ctxtop` to reset a high-context session (90.0% full / 180,000 of 200,000 tok, est. $0.32).

## Original Objective
Migrate the checkout service from the legacy payments client to the new idempotent PaymentsClient and update the tests.

## Session Metadata
- **Working Directory:** `/repo/checkout`
- **Previous Model:** `claude-sonnet-4-6` | **Turns:** 2
- **Source Transcript:** `~/.claude/projects/-repo-checkout/a1b2c3d4-1111-4222-8333-944455556666.jsonl`

## Files Touched
- `src/checkout/payments.py`
- `src/checkout/service.py`

## Most Used Tools
- `Edit` (2 calls)
- `Read` (1 calls)
- `Bash` (1 calls)

## Recent Unresolved Errors
- `Traceback (most recent call last):   File "src/checkout/service.py", line 88, in charge     raise PaymentError('idempotency key missing')`

## Continuation Instructions
1. Inspect the touched files above and run `git status` / `git diff` to verify current state.
2. Focus strictly on completing the original objective without re-reading unrelated directories.
3. Resolve any listed errors before opening new changes.
```

The brief is built only from the local transcript: the initial prompt, session metadata, touched file paths, tool counts, short error excerpts, and static continuation instructions. No LLM call is involved.

## CLI reference

| Command | Purpose |
| :--- | :--- |
| `ctxtop` | Launch the live curses TUI (plain-text fallback on non-TTY or Windows). |
| `ctxtop --once` | Print a single plain-text telemetry snapshot and exit. |
| `ctxtop --json` | Print the full `DashboardSnapshot` as JSON. |
| `ctxtop --sort context\|cost\|burn\|recent` | Override the default sort order for this run. |
| `ctxtop --probe-mcp` | Enable live stdio `tools/list` probing during a dashboard snapshot. |
| `ctxtop mcp-audit [--probe] [--format text\|json]` | Audit startup MCP tool-schema token bloat across local MCP configs. |
| `ctxtop handoff [session_id] [--output PATH]` | Export a compact Markdown handoff brief to `.ctxtop/handoffs/` (or `PATH`). |
| `ctxtop inspect <session_id>` | Dump the complete JSON breakdown for a single session (exact id or prefix). |
| `ctxtop pricing [--format text\|json]` | Show the built-in reference model pricing catalog. |
| `ctxtop doctor` | Diagnose local agent log directories, MCP configs, and live counts. |

## Agent surfaces

| Agent | Transcript location | Parsed from |
| :--- | :--- | :--- |
| Claude Code | `~/.claude/projects/*/*.jsonl` | Per-message `usage` blocks (input, output, cache read, cache creation), `tool_use` / `tool_result` content blocks, `cwd`, and timestamps. |
| OpenAI Codex CLI | `~/.codex/sessions/**/rollout-*.jsonl` | `session_meta` / `turn_context` model and cwd, `event_msg` `token_count` totals and last-turn usage, `response_item` function calls, outputs, and messages. |
| Gemini CLI | `~/.gemini/tmp/**/session-*.json` | `model`, `cwd`, `startTime`, `lastUpdated`, and per-message `tokens` (input, output, cached). |
| Cursor | Process scan only (`cursor-agent` / `cursor.app`) | Configuration-only MCP surface. SQLite state readers are on the roadmap. |

MCP configurations are scanned from these locations, in order:

- `<root>/.mcp.json`
- `<root>/.claude/settings.json`
- `~/.claude.json`
- `~/.claude/settings.json`
- `~/.cursor/mcp.json`
- `~/.gemini/settings.json`
- `~/.codex/config.toml` (`[mcp_servers.<name>]` tables)

## Configuration

Project configuration lives in `.ctxtop.toml` at the workspace root. Every key is optional; the defaults are:

```toml
[ui]
refresh_seconds = 1.5          # TUI refresh interval (minimum 0.25)
max_sessions = 25              # newest transcript files parsed per poll
active_window_minutes = 15     # a session is active if updated within this window
default_sort = "context"       # context | cost | burn | recent

[alerts]
context_warn_pct = 70.0        # CTX_WARN when context fill reaches this percentage
context_critical_pct = 85.0    # CTX_CRITICAL when context fill reaches this percentage
mcp_bloat_warn_tokens = 12000  # MCP_BLOAT when total startup schema tokens reach this
burn_usd_per_hour_warn = 15.0  # HIGH_BURN for active sessions at or above this burn rate

[paths]
handoff_dir = ".ctxtop/handoffs"   # relative to the workspace root
# Optional overrides (absolute paths, ~ is expanded):
# claude_dir = "~/.claude"
# codex_dir = "~/.codex"
# gemini_dir = "~/.gemini"
# cursor_dir = "~/.cursor"
```

### Alerts

| Alert | Meaning |
| :--- | :--- |
| `CTX_WARN(n%)` | Latest turn context fill is at or above `context_warn_pct`. |
| `CTX_CRITICAL(n%)` | Latest turn context fill is at or above `context_critical_pct`. Takes precedence over `CTX_WARN`. |
| `HIGH_BURN($x/hr)` | Session is active and its burn rate is at or above `burn_usd_per_hour_warn`. |
| `MCP_BLOAT(ntok)` | Total estimated MCP startup schema tokens across configs is at or above `mcp_bloat_warn_tokens`. Attached to every session in the snapshot. |

### How numbers are computed

- **Context fill %** = latest turn context tokens (input + cache read + cache write) divided by the model context window from the pricing catalog.
- **Estimated cost** = summed input, output, cache-read, and cache-write tokens multiplied by the model's per-million-token rates.
- **Burn rate** = total tokens and estimated cost divided by session duration (started to last update, minimum 30 seconds), expressed per minute and per hour.
- **MCP startup tokens** = heuristic profile by server name/command, or the exact `tools/list` payload size (characters / 4) when `--probe` is used.
- **Attribution** splits estimated context into conversation text, tool output, and the MCP schema total; text is estimated at roughly 4 characters per token.

## Pricing catalog

`ctxtop pricing` prints the built-in offline reference rates (USD per million tokens). Unknown models fall back to $3.00 / $15.00 with a 200,000-token window.

| Model prefix | Context window | Input | Output | Cache read | Cache write |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `claude-opus-4` | 200,000 | $15.00 | $75.00 | $1.500 | $18.75 |
| `claude-sonnet-4` | 200,000 | $3.00 | $15.00 | $0.300 | $3.75 |
| `claude-3-7-sonnet` | 200,000 | $3.00 | $15.00 | $0.300 | $3.75 |
| `claude-haiku-4` | 200,000 | $0.80 | $4.00 | $0.080 | $1.00 |
| `gpt-5.3-codex` | 200,000 | $2.50 | $10.00 | $0.250 | $2.50 |
| `gpt-5.2-codex` | 200,000 | $2.00 | $8.00 | $0.200 | $2.00 |
| `gpt-5` | 200,000 | $2.50 | $10.00 | $0.250 | $2.50 |
| `codex-mini` | 200,000 | $1.50 | $6.00 | $0.375 | $1.50 |
| `o3` | 200,000 | $2.00 | $8.00 | $0.500 | $2.00 |
| `gpt-4.1` | 1,000,000 | $2.00 | $8.00 | $0.500 | $2.00 |
| `gemini-2.5-pro` | 1,000,000 | $1.25 | $10.00 | $0.3125 | $1.25 |
| `gemini-2.5-flash` | 1,000,000 | $0.15 | $0.60 | $0.0375 | $0.15 |
| `gemini-3` | 1,000,000 | $1.50 | $10.00 | $0.375 | $1.50 |

## How it works

```text
[Local Filesystem & Process Table]
   |-- ~/.claude/projects/*/*.jsonl           --> SessionParserCache.parse_claude_jsonl()
   |-- ~/.codex/sessions/**/rollout-*.jsonl   --> SessionParserCache.parse_codex_jsonl()
   |-- ~/.gemini/tmp/**/session-*.json        --> SessionParserCache.parse_gemini_json()
   |-- .mcp.json / .claude.json / config.toml --> audit_mcp_configs() (heuristic or --probe)
   |-- /proc or ps -eo pid,rss,%cpu,args      --> discover_agent_processes()
                                                    |
                                                    v
                                          SnapshotCollector.collect()
                                            |-- pricing.py (cost, fill %, burn/min, $/hr)
                                            |-- alerts (CTX_WARN / CTX_CRITICAL / MCP_BLOAT / HIGH_BURN)
                                            v
                                      DashboardSnapshot (immutable)
                                         |-- Interactive curses TUI (ctxtop)
                                         |      +-- [h] export_handoff_brief() -> .ctxtop/handoffs/*.md
                                         |      +-- [m] MCP Startup Bloat Overlay
                                         |-- Plain-text snapshot (ctxtop --once)
                                         |-- Machine JSON (ctxtop --json / ctxtop inspect)
```

Transcripts are opened read-only. The JSONL parsers keep a per-file byte offset in memory, so each refresh only parses lines appended since the previous poll; a partially written trailing line is left for the next poll instead of being dropped. A transcript that shrinks (for example after rotation or truncation) is re-parsed from the start.

## Testing

```bash
python -m unittest discover -s tests -v
```

The suite covers pricing, burn, and context-fill math; `.ctxtop.toml` loading; incremental Claude, Codex, and Gemini parsing across appended writes; JSON and TOML MCP config scanning; a live stdio `tools/list` JSON-RPC probe; end-to-end collection with the plain-text dashboard; Markdown handoff export; and CLI JSON output. CI runs it on Ubuntu and Windows across Python 3.10, 3.12, and 3.13, plus a zero-network import gate over `src/ctxtop/`.

## Security boundaries

- 100% offline and read-only by default: no network calls, no telemetry, no API keys.
- No subprocesses by default: configured MCP server commands are launched only with an explicit `--probe` or `--probe-mcp`.
- Exported handoff briefs contain metadata, file paths, prompts, and short error excerpts from your transcripts; `.ctxtop/` is git-ignored.
- MCP token estimates without `--probe` are heuristics, not exact schema measurements.

See [SECURITY.md](SECURITY.md) for the full guarantee list and limitations.

## Roadmap

1. **v0.2.0: Sparkline burn-rate graphs and minutes-to-compaction ETA.** Track rolling per-minute token deltas in a ring buffer to render Unicode braille sparklines and predict the time remaining before auto-compaction.
2. **v0.3.0: Cursor and Windsurf SQLite state readers.** Read-only stdlib `sqlite3` URI readers (`?mode=ro&immutable=1`) for Cursor and Windsurf workspace session history.
3. **v0.4.0: Custom pricing and budget alert rules.** Per-model enterprise rates in `.ctxtop.toml` and local desktop notifications when daily spend crosses a threshold.
4. **v0.5.0: Native Rust/Ratatui single-binary port.** The same log parser and MCP schema auditor architecture as a sub-5 MB static binary with native Windows ConPTY support.

## Project layout

```text
agent-ctxtop/
|-- pyproject.toml
|-- .ctxtop.toml
|-- AGENTS.md
|-- SECURITY.md
|-- LICENSE
|-- README.md
|-- CONTRIBUTING.md
|-- CHANGELOG.md
|-- .gitignore
|-- docs/assets/demo.gif
|-- .github/
|   |-- workflows/
|   |   |-- ci.yml
|   |   |-- dependabot-auto-merge.yml
|   |   `-- scorecard.yml
|   |-- dependabot.yml
|   |-- CODEOWNERS
|   |-- PULL_REQUEST_TEMPLATE.md
|   `-- ISSUE_TEMPLATE/
|-- src/ctxtop/
|   |-- __init__.py
|   |-- __main__.py
|   |-- models.py
|   |-- config.py
|   |-- pricing.py
|   |-- discovery.py
|   |-- parsers.py
|   |-- mcp_audit.py
|   |-- handoff.py
|   |-- collector.py
|   |-- tui.py
|   `-- cli.py
`-- tests/
    `-- test_ctxtop.py
```

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup, local-first ground rules and pull-request checklist. Release history lives in [CHANGELOG.md](CHANGELOG.md), and questions or ideas are welcome in [Discussions](https://github.com/joe-shenouda/agent-ctxtop/discussions).

## License

MIT. See [LICENSE](LICENSE).
