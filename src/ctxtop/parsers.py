"""Incremental local session parsers for Claude Code, OpenAI Codex CLI, and Gemini CLI."""
from __future__ import annotations
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from ctxtop.config import CtxtopConfig
from ctxtop.models import ContextAttribution, SessionRecord, TokenUsage
from ctxtop.pricing import compute_burn_rates, compute_context_fill_pct, estimate_cost_usd, estimate_text_tokens

@dataclass
class _State:
    byte_offset: int = 0
    model: str = "unknown"
    cwd: str = ""
    started_at: str = ""
    updated_at: str = ""
    turn_count: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    latest_turn_context: int = 0
    conversation_tokens: int = 0
    tool_output_tokens: int = 0
    tool_counts: Counter[str] = field(default_factory=Counter)
    touched_files: list[str] = field(default_factory=list)
    initial_prompt: str = ""
    recent_errors: list[str] = field(default_factory=list)

def _parse_ts(raw: str) -> datetime | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None

def _add_file(st: _State, val: Any) -> None:
    if isinstance(val, str) and val.strip() and val.strip() not in st.touched_files and len(st.touched_files) < 50:
        st.touched_files.append(val.strip())

def _add_err(st: _State, text: str) -> None:
    s = " ".join(text.strip().splitlines())[:180]
    if s:
        st.recent_errors = [*st.recent_errors, s][-8:]

class SessionParserCache:
    """Caches incremental JSONL byte offsets so 1.5s polling only parses newly appended bytes."""

    def __init__(self) -> None:
        self._states: dict[Path, _State] = {}

    def _build(self, sid: str, agent: str, path: Path, st: _State, cfg: CtxtopConfig, mcp_tok: int, now: datetime) -> SessionRecord:
        mtime_iso = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        s_str, u_str = st.started_at or mtime_iso, st.updated_at or mtime_iso
        dt_s, dt_u = _parse_ts(s_str) or now, _parse_ts(u_str) or now
        is_active = max(0.0, (now - dt_u).total_seconds() / 60.0) <= float(cfg.ui.active_window_minutes)
        usage = TokenUsage(st.input_tokens, st.output_tokens, st.cache_read_tokens, st.cache_write_tokens)
        cost = estimate_cost_usd(usage, st.model)
        latest = st.latest_turn_context or usage.current_context_tokens
        win, pct = compute_context_fill_pct(latest, st.model)
        burn_m, burn_h = compute_burn_rates(usage, cost, max(30.0, (dt_u - dt_s).total_seconds()))
        alerts: list[str] = []
        if pct >= cfg.alerts.context_critical_pct:
            alerts.append(f"CTX_CRITICAL({pct:.0f}%)")
        elif pct >= cfg.alerts.context_warn_pct:
            alerts.append(f"CTX_WARN({pct:.0f}%)")
        if is_active and burn_h >= cfg.alerts.burn_usd_per_hour_warn:
            alerts.append(f"HIGH_BURN(${burn_h:.1f}/hr)")
        if mcp_tok >= cfg.alerts.mcp_bloat_warn_tokens:
            alerts.append(f"MCP_BLOAT({mcp_tok:,}tok)")
        return SessionRecord(
            session_id=sid, agent=agent, model=st.model, cwd=st.cwd, log_path=str(path),
            started_at=s_str, updated_at=u_str, is_active=is_active, turn_count=st.turn_count,
            usage=usage, latest_turn_context=latest, context_window=win, context_fill_pct=pct,
            estimated_cost_usd=cost, burn_tokens_per_min=burn_m, burn_usd_per_hour=burn_h,
            attribution=ContextAttribution(st.conversation_tokens, st.tool_output_tokens, mcp_tok),
            top_tools=tuple(st.tool_counts.most_common(6)), touched_files=tuple(st.touched_files[:15]),
            initial_prompt=st.initial_prompt, recent_errors=tuple(st.recent_errors), alerts=tuple(alerts),
        )

    def _tail_jsonl(self, path: Path, consumer: Any) -> _State:
        size = path.stat().st_size
        st = self._states.get(path)
        if st is None or size < st.byte_offset:
            st = _State()
            self._states[path] = st
        if size > st.byte_offset:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                fh.seek(st.byte_offset)
                while True:
                    line_start = fh.tell()
                    raw = fh.readline()
                    if not raw:
                        break
                    if not raw.endswith("\n"):
                        st.byte_offset = line_start  # partial trailing line; retry next poll
                        break
                    st.byte_offset = fh.tell()
                    if not raw.strip():
                        continue
                    try:
                        obj = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict):
                        consumer(obj, st)
        return st

    def parse_claude_jsonl(self, path: Path, cfg: CtxtopConfig, *, mcp_schema_tokens: int = 0, now: datetime | None = None) -> SessionRecord:
        st = self._tail_jsonl(path, self._consume_claude)
        return self._build(path.stem[:16], "claude", path, st, cfg, mcp_schema_tokens, now or datetime.now(timezone.utc))

    def _consume_claude(self, obj: dict[str, Any], st: _State) -> None:
        if isinstance(obj.get("timestamp"), str):
            st.started_at = st.started_at or obj["timestamp"]
            st.updated_at = obj["timestamp"]
        if isinstance(obj.get("cwd"), str):
            st.cwd = obj["cwd"]
        msg = obj.get("message")
        if not isinstance(msg, dict):
            return
        if isinstance(msg.get("model"), str):
            st.model = msg["model"]
        u = msg.get("usage")
        if isinstance(u, dict):
            i, o = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
            cr, cw = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
            st.input_tokens += i; st.output_tokens += o; st.cache_read_tokens += cr; st.cache_write_tokens += cw
            if (i + cr + cw) > 0:
                st.latest_turn_context = i + cr + cw
            st.turn_count += 1
        content = msg.get("content") if msg.get("content") is not None else obj.get("content")
        role = str(msg.get("role") or obj.get("type") or "").lower()
        if isinstance(content, str):
            st.conversation_tokens += estimate_text_tokens(content)
            if role == "user" and not st.initial_prompt:
                st.initial_prompt = " ".join(content.split())[:220]
        elif isinstance(content, list):
            for b in content:
                if not isinstance(b, dict):
                    continue
                bt = b.get("type")
                if bt == "text":
                    t = str(b.get("text") or "")
                    st.conversation_tokens += estimate_text_tokens(t)
                    if role == "user" and not st.initial_prompt and t.strip():
                        st.initial_prompt = " ".join(t.split())[:220]
                elif bt == "tool_use":
                    st.tool_counts[str(b.get("name") or "unknown")] += 1
                    ti = b.get("input")
                    if isinstance(ti, dict):
                        for k in ("file_path", "path", "target_file", "notebook_path"):
                            _add_file(st, ti.get(k))
                elif bt == "tool_result":
                    r = b.get("content")
                    rt = r if isinstance(r, str) else json.dumps(r or "")
                    st.tool_output_tokens += estimate_text_tokens(rt)
                    if b.get("is_error") is True:
                        _add_err(st, rt)

    def parse_codex_jsonl(self, path: Path, cfg: CtxtopConfig, *, mcp_schema_tokens: int = 0, now: datetime | None = None) -> SessionRecord:
        st = self._tail_jsonl(path, self._consume_codex)
        return self._build(path.stem.replace("rollout-", "")[:16], "codex", path, st, cfg, mcp_schema_tokens, now or datetime.now(timezone.utc))

    def _consume_codex(self, obj: dict[str, Any], st: _State) -> None:
        if isinstance(obj.get("timestamp"), str):
            st.started_at = st.started_at or obj["timestamp"]
            st.updated_at = obj["timestamp"]
        et = obj.get("type")
        p = obj.get("payload") if isinstance(obj.get("payload"), dict) else obj
        if et in ("session_meta", "turn_context"):
            if isinstance(p.get("model"), str): st.model = p["model"]
            if isinstance(p.get("cwd"), str): st.cwd = p["cwd"]
        elif et == "event_msg" and p.get("type") == "token_count":
            info = p.get("info") if isinstance(p.get("info"), dict) else {}
            tot, last = info.get("total_token_usage") or {}, info.get("last_token_usage") or {}
            if isinstance(tot, dict) and tot:
                st.input_tokens = int(tot.get("input_tokens") or 0)
                st.output_tokens = int(tot.get("output_tokens") or 0)
                st.cache_read_tokens = int(tot.get("cached_input_tokens") or 0)
            if isinstance(last, dict) and last:
                st.latest_turn_context = int(last.get("input_tokens") or 0) + int(last.get("cached_input_tokens") or 0)
            st.turn_count += 1
        elif et == "response_item":
            it = p.get("type")
            if it == "function_call":
                st.tool_counts[str(p.get("name") or "tool")] += 1
                try:
                    args = json.loads(p.get("arguments") or "{}")
                    if isinstance(args, dict):
                        for k in ("path", "file_path", "target"):
                            _add_file(st, args.get(k))
                except json.JSONDecodeError:
                    pass
            elif it == "function_call_output":
                out = str(p.get("output") or "")
                st.tool_output_tokens += estimate_text_tokens(out)
                if "error" in out.lower() or "traceback" in out.lower():
                    _add_err(st, out)
            elif it == "message" and isinstance(p.get("content"), list):
                role = str(p.get("role") or "").lower()
                for part in p["content"]:
                    if isinstance(part, dict) and isinstance(part.get("text"), str):
                        st.conversation_tokens += estimate_text_tokens(part["text"])
                        if role == "user" and not st.initial_prompt and part["text"].strip():
                            st.initial_prompt = " ".join(part["text"].split())[:220]

    def parse_gemini_json(self, path: Path, cfg: CtxtopConfig, *, mcp_schema_tokens: int = 0, now: datetime | None = None) -> SessionRecord:
        st = _State()
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except (OSError, json.JSONDecodeError):
            data = {}
        if isinstance(data, dict):
            st.model = str(data.get("model") or "gemini-2.5-pro")
            st.cwd, st.started_at, st.updated_at = str(data.get("cwd") or ""), str(data.get("startTime") or ""), str(data.get("lastUpdated") or "")
            for m in data.get("messages") or []:
                if not isinstance(m, dict):
                    continue
                if isinstance(m.get("model"), str): st.model = m["model"]
                toks = m.get("tokens")
                if isinstance(toks, dict):
                    i, o, c = int(toks.get("input") or 0), int(toks.get("output") or 0), int(toks.get("cached") or 0)
                    st.input_tokens += i; st.output_tokens += o; st.cache_read_tokens += c
                    st.latest_turn_context = i + c; st.turn_count += 1
                if isinstance(m.get("content"), str):
                    st.conversation_tokens += estimate_text_tokens(m["content"])
                    if str(m.get("role") or m.get("type") or "").lower() == "user" and not st.initial_prompt:
                        st.initial_prompt = " ".join(m["content"].split())[:220]
        return self._build(path.stem.replace("session-", "")[:16], "gemini", path, st, cfg, mcp_schema_tokens, now or datetime.now(timezone.utc))

def discover_session_files(config: CtxtopConfig) -> list[tuple[str, Path]]:
    found: list[tuple[float, str, Path]] = []
    scans = (
        ("claude", config.paths.claude_dir / "projects", "*.jsonl"),
        ("codex", config.paths.codex_dir / "sessions", "rollout-*.jsonl"),
        ("gemini", config.paths.gemini_dir / "tmp", "session-*.json"),
    )
    for agent, root, glob in scans:
        if root.is_dir():
            for p in root.rglob(glob):
                try:
                    found.append((p.stat().st_mtime, agent, p))
                except OSError:
                    continue
    found.sort(key=lambda x: x[0], reverse=True)
    return [(a, p) for _, a, p in found[: config.ui.max_sessions]]
