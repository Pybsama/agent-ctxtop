# Security Policy & Threat Model

## Design Guarantees

1. **100% Offline and Read-Only by Default.** agent-ctxtop makes zero outbound network calls, emits zero telemetry, and requires zero API keys. Transcripts and MCP configuration files are opened read-only. CI enforces a zero-network import gate across `src/ctxtop/`.
2. **Zero Subprocess Execution in Default Mode.** The heuristic MCP auditor never launches a configured MCP server. Live JSON-RPC stdio probing (`initialize` then `tools/list`) runs only when you explicitly pass `--probe` (`ctxtop mcp-audit`) or `--probe-mcp` (`ctxtop` dashboard snapshot).
3. **Handoff Brief Privacy.** Exported Markdown contains only session metadata, the initial objective, touched file paths, tool call counts, and short error snippets. Briefs are written under `.ctxtop/handoffs/`, which is git-ignored by default.
4. **Read-Only Transcript Access.** Session logs are opened in read mode only; the incremental parser tracks byte offsets in memory and never writes to agent transcript or MCP configuration files.

## Scope & Honest Limitations

- **Heuristic MCP estimates are approximate.** Without `--probe`, startup schema tokens are estimated from known server profiles (tools x average tokens per tool). They indicate order of magnitude, not exact payload size. Use `--probe` for the measured `tools/list` response size.
- **Live probing executes the configured server command.** Only run `--probe` or `--probe-mcp` against MCP servers you trust.
- **Pricing is an offline reference catalog.** Rates in `pricing.py` are fixed reference values and do not track provider price changes, subscription plans, batch discounts, or regional taxes. Estimated costs are informational, not billing-grade.
- **Token attribution is estimated.** Conversation and tool-output tokens are derived from payload length (roughly 4 characters per token), not from the model tokenizer. MCP schema tokens use the total across all scanned configs and are reported against each session.
- **Process discovery is best-effort.** Linux reads `/proc`, and macOS/Linux fall back to `ps -eo`. On Windows the process table scan is skipped and session-log parsing still works. Command-line matching can miss agents launched through unusual wrappers.
- **Handoff briefs are sensitive.** They can contain the original prompt, file paths, and error excerpts from a transcript. Store and share them with the same care as the transcript itself.
- **Transcript formats can change.** If an agent changes its on-disk schema, unknown fields are ignored and parsing degrades gracefully instead of crashing.

## Reporting a Vulnerability

Please report suspected vulnerabilities through GitHub's private vulnerability reporting on this repository (Security tab, then Report a vulnerability) rather than a public issue.
