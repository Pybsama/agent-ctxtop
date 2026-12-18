# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-12-18

### Added

- Initial release: local htop-style live terminal dashboard for Claude Code, OpenAI Codex CLI and Gemini CLI sessions showing context-window fill, token burn, USD cost, alerts and discovered agent processes.
- MCP startup schema bloat auditor with heuristic server profiles and opt-in live stdio `tools/list` probing.
- One-key Markdown handoff brief exporter, incremental JSONL/JSON transcript parsers and an offline pricing catalog.
- Interactive curses TUI with automatic plain-text and JSON fallback for non-TTY pipes and Windows.
- CLI commands: `ctxtop`, `--once`, `--json`, `mcp-audit`, `handoff`, `inspect`, `pricing` and `doctor`.
- Cross-platform CI matrix (Ubuntu and Windows on Python 3.10, 3.12 and 3.13) and zero-network import gate; 4 unit and integration tests.
