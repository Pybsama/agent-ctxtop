"""Zero-dependency curses live TUI and non-TTY plain-text dashboard renderer."""
from __future__ import annotations
import time
from collections import deque
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from ctxtop import __version__
from ctxtop.collector import SnapshotCollector
from ctxtop.config import CtxtopConfig
from ctxtop.handoff import export_handoff_brief
from ctxtop.models import DashboardSnapshot

SORT_MODES = ("context", "cost", "burn", "recent")
SPARK_BLOCKS = "▁▂▃▄▅▆▇█"


class BurnHistory:
    """In-memory token deltas for the active logs in the latest TUI snapshot."""

    def __init__(self, capacity: int) -> None:
        self._capacity = capacity
        self._minute: int | None = None
        self._logs: dict[str, tuple[int, deque[int]]] = {}

    def update(self, snap: DashboardSnapshot) -> None:
        minute = int(datetime.fromisoformat(snap.generated_at).timestamp() // 60)
        # After a gap we cannot attribute the unseen tokens to individual minutes.
        if self._minute is not None and minute - self._minute not in (0, 1):
            self._logs.clear()
        active = {}
        for session in snap.sessions:
            if not session.is_active:
                continue
            # Display IDs can be truncated and the row order can change on refresh.
            previous = self._logs.get(session.log_path)
            total = session.usage.total_tokens
            if previous is None or total < previous[0]:
                samples = deque([0], maxlen=self._capacity)
            else:
                last_total, samples = previous
                if minute != self._minute:
                    samples.append(0)
                samples[-1] += total - last_total
            active[session.log_path] = (total, samples)
        self._logs = active
        self._minute = minute

    def samples(self, log_path: str) -> tuple[int, ...]:
        entry = self._logs.get(log_path)
        return tuple(entry[1]) if entry else ()


def render_sparkline(samples: Sequence[int]) -> str:
    """Scale minute deltas to the visible peak, reserving the lowest block for zero."""
    peak = max(samples, default=0) or 1
    top = len(SPARK_BLOCKS) - 1
    return "".join(SPARK_BLOCKS[(value * top + peak - 1) // peak] for value in samples)


def render_progress_bar(pct: float, width: int = 12) -> str:
    c = max(0.0, min(100.0, pct))
    f = int(round((c / 100.0) * width))
    return f"[{'#' * f}{'-' * (width - f)}] {c:5.1f}%"

def render_plain_dashboard(snap: DashboardSnapshot, *, sort_by: str = "context") -> str:
    lines = [
        f"ctxtop v{__version__} | Active: {snap.active_session_count} | Procs: {len(snap.processes)} | "
        f"Burn: {snap.total_burn_tokens_per_min:,.0f} tok/m (${snap.total_burn_usd_per_hour:.2f}/hr) | "
        f"Cost: ${snap.total_cost_usd:.2f} | MCP: {snap.total_mcp_schema_tokens:,} tok",
        "-" * 108,
        f"{'ST':3s} {'AGENT':7s} {'SESSION':16s} {'MODEL':18s} {'CONTEXT FILL':22s} {'BURN/MIN':10s} {'COST':8s} ALERTS",
        "-" * 108,
    ]
    if not snap.sessions:
        lines.append("  (No local Claude Code, Codex CLI, or Gemini CLI sessions discovered.)")
    for s in snap.sessions[:15]:
        al = ", ".join(s.alerts) if s.alerts else "-"
        lines.append(
            f"{'ACT' if s.is_active else 'idl':3s} {s.agent:7s} {s.session_id[:16]:16s} {s.model[:18]:18s} "
            f"{render_progress_bar(s.context_fill_pct, 10):22s} {s.burn_tokens_per_min:9,.0f} ${s.estimated_cost_usd:6.2f} {al}"
        )
    if snap.mcp_servers:
        lines.extend(["", "Top MCP Startup Schema Overhead:"])
        for m in snap.mcp_servers[:6]:
            lines.append(f"  - {m.name:20s} {m.tool_count:3d} tools  ~{m.estimated_tokens:6,} tok  ({m.probe_method}) {m.warning}")
    lines.append(f"\nSorted by: {sort_by} | Snapshot at {snap.generated_at}")
    return "\n".join(lines)

def _put(win: Any, y: int, x: int, text: str, attr: int = 0) -> None:
    my, mx = win.getmaxyx()
    if 0 <= y < my and x < mx:
        try:
            win.addstr(y, x, text[: max(0, mx - x - 1)], attr)
        except Exception:
            pass

def run_interactive_tui(collector: SnapshotCollector, config: CtxtopConfig) -> int:
    try:
        import curses
    except ImportError:
        print(render_plain_dashboard(collector.collect(), sort_by=config.ui.default_sort))
        return 0

    def _loop(stdscr: Any) -> int:
        curses.curs_set(0); stdscr.nodelay(True); curses.start_color(); curses.use_default_colors()
        for pair, fg in ((1, curses.COLOR_CYAN), (2, curses.COLOR_GREEN), (3, curses.COLOR_YELLOW), (4, curses.COLOR_RED)):
            curses.init_pair(pair, fg, -1)
        sidx = SORT_MODES.index(config.ui.default_sort) if config.ui.default_sort in SORT_MODES else 0
        sel, mcp_view, last_t = 0, False, 0.0
        banner = "[j/k] Select  [s] Sort  [h] Handoff  [m] MCP Audit  [r] Refresh  [q] Quit"
        try:
            SPARK_BLOCKS.encode(stdscr.encoding)
            show_trend = True
        except UnicodeEncodeError:
            show_trend = False
        history = BurnHistory(config.ui.sparkline_samples)
        snap = collector.collect(sort_by=SORT_MODES[sidx])
        history.update(snap)
        while True:
            if time.monotonic() - last_t >= config.ui.refresh_seconds:
                snap = collector.collect(sort_by=SORT_MODES[sidx])
                history.update(snap)
                last_t = time.monotonic()
            sel = max(0, min(sel, len(snap.sessions) - 1)) if snap.sessions else 0
            stdscr.erase(); my, mx = stdscr.getmaxyx()
            hdr = (
                f" ctxtop v{__version__} | Act:{snap.active_session_count} Procs:{len(snap.processes)} | "
                f"Burn:{snap.total_burn_tokens_per_min:,.0f} tok/m (${snap.total_burn_usd_per_hour:.2f}/hr) | "
                f"Cost:${snap.total_cost_usd:.2f} | MCP:{snap.total_mcp_schema_tokens:,} tok "
            )
            _put(stdscr, 0, 0, hdr.ljust(mx - 1), curses.color_pair(1) | curses.A_REVERSE | curses.A_BOLD)
            if mcp_view:
                _put(stdscr, 2, 1, "MCP STARTUP SCHEMA BLOAT AUDIT (press 'm' to return)", curses.A_BOLD)
                for r, m in enumerate(snap.mcp_servers[: max(1, my - 5)], start=4):
                    attr = curses.color_pair(4) if m.warning else curses.color_pair(2)
                    _put(stdscr, r, 2, f"{m.name:20s} {m.tool_count:3d} tools ~{m.estimated_tokens:6,} tok [{m.probe_method:9s}] {m.source_file}", attr)
            else:
                left = f" {'ST':3s} {'AGENT':7s} {'SESSION':16s} {'MODEL':18s} {'CONTEXT FILL':21s}"
                right = f" {'BURN/M':9s} {'COST':8s} ALERTS"
                width = min(max(5, config.ui.sparkline_samples), mx - len(left) - len(right) - 2)
                heading = f" {'TREND':>{width}}" if show_trend and width >= 5 else ""
                _put(stdscr, 2, 0, left + heading + right, curses.A_BOLD | curses.A_UNDERLINE)
                for idx, s in enumerate(snap.sessions[: max(1, my - 10)]):
                    c = 4 if s.context_fill_pct >= config.alerts.context_critical_pct else (3 if s.context_fill_pct >= config.alerts.context_warn_pct else 2)
                    trend = ""
                    if heading:
                        values = history.samples(s.log_path)[-width:]
                        trend = f" {render_sparkline(values):>{width}}"
                    line = (
                        f" {'ACT' if s.is_active else 'idl':3s} {s.agent:7s} {s.session_id[:16]:16s} {s.model[:18]:18s} "
                        f"{render_progress_bar(s.context_fill_pct, 10):21s}{trend} {s.burn_tokens_per_min:8,.0f} "
                        f"${s.estimated_cost_usd:6.2f} {','.join(s.alerts) or '-'}"
                    )
                    _put(stdscr, 3 + idx, 0, line, curses.color_pair(c) | (curses.A_REVERSE if idx == sel else 0))
                if snap.sessions and my > 10:
                    cur = snap.sessions[sel]; dy = my - 6
                    _put(stdscr, dy, 0, f" X-RAY: {cur.agent}:{cur.session_id} ({cur.model}) | CWD: {cur.cwd or '-'}", curses.color_pair(1) | curses.A_BOLD)
                    _put(stdscr, dy + 1, 0, f"  Window: {cur.latest_turn_context:,}/{cur.context_window:,} ({cur.context_fill_pct:.1f}%) | Conv:{cur.attribution.conversation_tokens:,} ToolOut:{cur.attribution.tool_output_tokens:,} MCP:{cur.attribution.mcp_schema_tokens:,}")
                    _put(stdscr, dy + 2, 0, f"  Tools: {', '.join(f'{t}({n})' for t, n in cur.top_tools) or '-'}")
                    _put(stdscr, dy + 3, 0, f"  Files: {', '.join(cur.touched_files[:5]) or '-'}")
            _put(stdscr, my - 1, 0, f" {banner} | Sort:{SORT_MODES[sidx]} ".ljust(mx - 1), curses.A_REVERSE)
            stdscr.refresh()
            ch = stdscr.getch()
            if ch in (ord("q"), ord("Q")): return 0
            if ch in (ord("j"), curses.KEY_DOWN) and snap.sessions: sel = min(len(snap.sessions) - 1, sel + 1)
            elif ch in (ord("k"), curses.KEY_UP) and snap.sessions: sel = max(0, sel - 1)
            elif ch in (ord("s"), ord("S")): sidx = (sidx + 1) % len(SORT_MODES); last_t = 0.0
            elif ch in (ord("m"), ord("M")): mcp_view = not mcp_view
            elif ch in (ord("r"), ord("R")): last_t = 0.0
            elif ch in (ord("h"), ord("H")) and snap.sessions:
                out_p, tok = export_handoff_brief(snap.sessions[sel], config)
                banner = f"Exported handoff (~{tok} tok) -> {out_p}"
            time.sleep(0.08)

    return int(curses.wrapper(_loop))
