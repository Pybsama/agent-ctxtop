"""Complete unit and integration test suite for agent-ctxtop."""
import io, json, sys, tempfile, unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
from ctxtop import tui
from ctxtop.cli import main
from ctxtop.collector import SnapshotCollector
from ctxtop.config import CtxtopConfig, PathsConfig, load_config
from ctxtop.handoff import export_handoff_brief, render_handoff_markdown
from ctxtop.mcp_audit import audit_mcp_configs, probe_mcp_tools_list
from ctxtop.models import DashboardSnapshot, SessionRecord, TokenUsage
from ctxtop.parsers import SessionParserCache
from ctxtop.pricing import compute_burn_rates, compute_context_fill_pct, estimate_cost_usd
from ctxtop.tui import render_plain_dashboard

MOCK_MCP = (
    'import json,sys\nfor l in sys.stdin:\n'
    ' if not l.strip(): continue\n r=json.loads(l)\n'
    ' if r.get("method")=="initialize": print(json.dumps({"jsonrpc":"2.0","id":r["id"],"result":{"protocolVersion":"2024-11-05"}}),flush=True)\n'
    ' elif r.get("method")=="tools/list": print(json.dumps({"jsonrpc":"2.0","id":r["id"],"result":{"tools":[{"name":"search","inputSchema":{}},{"name":"sql","inputSchema":{}}]}}),flush=True)\n'
)

class TestCtxtop(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.now = datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_pricing_burn_and_config(self) -> None:
        u = TokenUsage(100_000, 10_000, 500_000, 50_000)
        cost = estimate_cost_usd(u, "claude-sonnet-4-6")
        self.assertAlmostEqual(cost, 0.7875, places=4)
        win, pct = compute_context_fill_pct(170_000, "claude-sonnet-4-6")
        self.assertEqual(win, 200_000); self.assertAlmostEqual(pct, 85.0, places=1)
        tok_m, usd_h = compute_burn_rates(u, cost, 600.0)
        self.assertAlmostEqual(tok_m, 66_000.0, places=1); self.assertAlmostEqual(usd_h, 4.725, places=3)
        (self.root / ".ctxtop.toml").write_text('[ui]\ndefault_sort = "cost"\n[alerts]\ncontext_critical_pct = 90.0\n', encoding="utf-8")
        cfg = load_config(self.root)
        self.assertEqual(cfg.ui.default_sort, "cost"); self.assertAlmostEqual(cfg.alerts.context_critical_pct, 90.0)

    def test_incremental_parsers_all_three_agents(self) -> None:
        cfg = CtxtopConfig(workspace_root=self.root)
        cache = SessionParserCache()
        # Claude incremental tailing
        cl = self.root / "s1.jsonl"
        cl.write_text(json.dumps({"timestamp":"2026-12-18T09:50:00Z","cwd":"/repo","message":{"role":"user","content":"Fix auth"}}) + "\n" +
                      json.dumps({"timestamp":"2026-12-18T09:52:00Z","message":{"role":"assistant","model":"claude-sonnet-4-6","usage":{"input_tokens":40000,"output_tokens":2000,"cache_read_input_tokens":135000,"cache_creation_input_tokens":5000},"content":[{"type":"tool_use","name":"Edit","input":{"file_path":"src/auth.py"}}]}})+"\n", encoding="utf-8")
        r1 = cache.parse_claude_jsonl(cl, cfg, mcp_schema_tokens=14000, now=self.now)
        self.assertEqual(r1.latest_turn_context, 180_000); self.assertTrue(any("CTX_CRITICAL" in a for a in r1.alerts))
        with cl.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"timestamp":"2026-12-18T09:55:00Z","message":{"role":"assistant","model":"claude-sonnet-4-6","usage":{"input_tokens":5000,"output_tokens":1000,"cache_read_input_tokens":180000}}})+"\n")
        r2 = cache.parse_claude_jsonl(cl, cfg, mcp_schema_tokens=14000, now=self.now)
        self.assertEqual(r2.turn_count, 2); self.assertEqual(r2.usage.output_tokens, 3000)
        # Codex & Gemini
        cx = self.root / "rollout-01.jsonl"
        cx.write_text(json.dumps({"timestamp":"2026-12-18T09:56:00Z","type":"session_meta","payload":{"model":"gpt-5.3-codex","cwd":"/api"}})+"\n"+
                      json.dumps({"timestamp":"2026-12-18T09:58:00Z","type":"event_msg","payload":{"type":"token_count","info":{"total_token_usage":{"input_tokens":60000,"output_tokens":4000,"cached_input_tokens":90000},"last_token_usage":{"input_tokens":20000,"cached_input_tokens":90000}}}})+"\n", encoding="utf-8")
        self.assertEqual(cache.parse_codex_jsonl(cx, cfg, now=self.now).latest_turn_context, 110_000)
        gm = self.root / "session-g1.json"
        gm.write_text(json.dumps({"model":"gemini-2.5-pro","lastUpdated":"2026-12-18T09:58:00Z","messages":[{"role":"model","tokens":{"input":50000,"output":3000,"cached":100000}}]}), encoding="utf-8")
        self.assertEqual(cache.parse_gemini_json(gm, cfg, now=self.now).context_window, 1_000_000)

    def test_mcp_audit_and_live_probe(self) -> None:
        (self.root / ".mcp.json").write_text(json.dumps({"mcpServers":{"playwright":{"command":"npx","args":["-y","@playwright/mcp"]}}}), encoding="utf-8")
        codex_d = self.root / "cx"; codex_d.mkdir()
        (codex_d / "config.toml").write_text('[mcp_servers.github]\ncommand = "npx"\nargs = ["-y", "@modelcontextprotocol/server-github"]\n', encoding="utf-8")
        cfg = CtxtopConfig(self.root, paths=PathsConfig(self.root/"nc", codex_d, self.root/"ng", self.root/"nu"))
        names = [m.name for m in audit_mcp_configs(cfg)]
        self.assertIn("playwright", names); self.assertIn("github", names)
        probed = probe_mcp_tools_list([sys.executable, "-c", MOCK_MCP])
        self.assertIsNotNone(probed); self.assertEqual(probed[0], 2)

    def test_collector_handoff_and_cli(self) -> None:
        cp = self.root / "fc" / "projects" / "demo"; cp.mkdir(parents=True)
        (cp / "sess99.jsonl").write_text(json.dumps({"timestamp":"2026-12-18T09:58:00Z","cwd":str(self.root),"message":{"role":"user","content":"Migrate checkout"}})+"\n"+
                                         json.dumps({"timestamp":"2026-12-18T09:59:00Z","message":{"role":"assistant","model":"claude-opus-4-6","usage":{"input_tokens":50000,"output_tokens":4000,"cache_read_input_tokens":125000},"content":[{"type":"tool_use","name":"Edit","input":{"file_path":"src/checkout.py"}}]}})+"\n", encoding="utf-8")
        cfg = CtxtopConfig(self.root, paths=PathsConfig(self.root/"fc", self.root/"nx", self.root/"ng", self.root/"nu"))
        snap = SnapshotCollector(cfg).collect(include_processes=False, now=self.now)
        self.assertIn("sess99", render_plain_dashboard(snap))
        out_p, tok = export_handoff_brief(snap.sessions[0], cfg)
        self.assertTrue(out_p.is_file()); self.assertLess(tok, 500)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.assertEqual(main(["pricing", "--format", "json"]), 0)
        self.assertGreaterEqual(len(json.loads(buf.getvalue())), 10)

    def test_handoff_tool_call_pluralization(self) -> None:
        s = SessionRecord(
            session_id="s1", agent="claude", model="claude-sonnet-4-6", cwd="/repo",
            log_path="/tmp/s1.jsonl", started_at="", updated_at="", is_active=True,
            turn_count=1, usage=TokenUsage(), latest_turn_context=180000, context_window=200000,
            context_fill_pct=90.0, estimated_cost_usd=0.32, burn_tokens_per_min=0.0,
            burn_usd_per_hour=0.0, top_tools=(("Read", 1), ("Edit", 2)),
        )
        md = render_handoff_markdown(s)
        self.assertIn("- `Read` (1 call)", md)
        self.assertIn("- `Edit` (2 calls)", md)
        self.assertNotIn("(1 calls)", md)

    def test_sparkline_samples_config(self) -> None:
        self.assertEqual(load_config(self.root).ui.sparkline_samples, 8)
        for value, expected in ((0, 1), (12, 12), (999, 60)):
            (self.root / ".ctxtop.toml").write_text(f"[ui]\nsparkline_samples = {value}\n", encoding="utf-8")
            self.assertEqual(load_config(self.root).ui.sparkline_samples, expected)

    def test_render_sparkline(self) -> None:
        self.assertEqual(tui.render_sparkline(()), "")
        self.assertEqual(tui.render_sparkline((0, 0)), "▁▁")
        self.assertEqual(tui.render_sparkline(range(8)), "▁▂▃▄▅▆▇█")
        self.assertEqual(tui.render_sparkline((500, 0, 500)), "█▁█")

    def _session(self, total: int, path: str = "a", active: bool = True) -> SessionRecord:
        return SessionRecord(
            session_id="same-prefix", agent="codex", model="demo", cwd="", log_path=path,
            started_at="", updated_at="", is_active=active, turn_count=1,
            usage=TokenUsage(input_tokens=total), latest_turn_context=0, context_window=200000,
            context_fill_pct=0.0, estimated_cost_usd=0.0, burn_tokens_per_min=0.0, burn_usd_per_hour=0.0,
        )

    def _snapshot(self, seconds: int, *sessions: SessionRecord) -> DashboardSnapshot:
        stamp = (self.now + timedelta(seconds=seconds)).isoformat()
        return DashboardSnapshot(stamp, (), sessions, (), 0.0, 0.0, 0.0, 0, sum(s.is_active for s in sessions))

    def test_burn_history_samples_minutes_not_refreshes(self) -> None:
        history = tui.BurnHistory(3)
        for second, total in ((0, 100), (10, 105), (59, 110), (60, 112), (89, 117), (120, 117)):
            history.update(self._snapshot(second, self._session(total)))
        self.assertEqual(history.samples("a"), (10, 7, 0))
        history.update(self._snapshot(180, self._session(119)))
        self.assertEqual(history.samples("a"), (7, 0, 2))
        history.update(self._snapshot(181, self._session(1)))
        self.assertEqual(history.samples("a"), (0,))

    def test_burn_history_tracks_active_logs_across_sorting(self) -> None:
        history = tui.BurnHistory(3)
        history.update(self._snapshot(0, self._session(1), self._session(50, "b")))
        history.update(self._snapshot(15, self._session(51, "b"), self._session(6)))
        self.assertEqual(history.samples("a"), (5,))
        self.assertEqual(history.samples("b"), (1,))
        history.update(self._snapshot(60, self._session(7, active=False)))
        self.assertEqual(history.samples("a"), ())
        self.assertEqual(history.samples("b"), ())

    def test_burn_history_restarts_after_missed_minutes(self) -> None:
        history = tui.BurnHistory(8)
        history.update(self._snapshot(0, self._session(100)))
        history.update(self._snapshot(15, self._session(125)))
        history.update(self._snapshot(180, self._session(5000)))
        self.assertEqual(history.samples("a"), (0,))
        history.update(self._snapshot(185, self._session(5100)))
        self.assertEqual(history.samples("a"), (100,))

    def test_tui_sparkline_leaves_plain_output_unchanged(self) -> None:
        from unittest.mock import MagicMock, patch

        snap = self._snapshot(0, self._session(50))
        screen, curses, collector = MagicMock(), MagicMock(), MagicMock()
        curses.wrapper.side_effect = lambda loop: loop(screen)
        collector.collect.return_value = snap
        screen.encoding = "utf-8"
        screen.getmaxyx.return_value = (24, 128)
        screen.getch.return_value = ord("q")
        with patch.dict(sys.modules, {"curses": curses}):
            self.assertEqual(tui.run_interactive_tui(collector, CtxtopConfig(self.root)), 0)
        rows = {call.args[0]: call.args[2] for call in screen.addstr.call_args_list}
        self.assertIn("TREND", rows[2])
        self.assertIn("▁", rows[3])
        self.assertNotIn("TREND", render_plain_dashboard(snap))
        self.assertNotIn("▁", render_plain_dashboard(snap))
        for width, encoding in ((88, "utf-8"), (128, "ascii")):
            screen.encoding = encoding
            screen.getmaxyx.return_value = (24, width)
            screen.addstr.reset_mock()
            with patch.dict(sys.modules, {"curses": curses}):
                self.assertEqual(tui.run_interactive_tui(collector, CtxtopConfig(self.root)), 0)
            rows = {call.args[0]: call.args[2] for call in screen.addstr.call_args_list}
            self.assertNotIn("TREND", rows[2])
            self.assertIn("same-prefix", rows[3])
            self.assertNotIn("▁", rows[3])
