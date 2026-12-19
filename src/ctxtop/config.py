"""Zero-dependency TOML config loader for .ctxtop.toml and Codex config.toml (Python 3.10+)."""
from __future__ import annotations
import ast, re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

@dataclass(frozen=True)
class UiConfig:
    refresh_seconds: float = 1.5
    max_sessions: int = 25
    active_window_minutes: int = 15
    default_sort: str = "context"
    sparkline_samples: int = 8

@dataclass(frozen=True)
class AlertConfig:
    context_warn_pct: float = 70.0
    context_critical_pct: float = 85.0
    mcp_bloat_warn_tokens: int = 12000
    burn_usd_per_hour_warn: float = 15.0

@dataclass(frozen=True)
class PathsConfig:
    claude_dir: Path = field(default_factory=lambda: Path.home() / ".claude")
    codex_dir: Path = field(default_factory=lambda: Path.home() / ".codex")
    gemini_dir: Path = field(default_factory=lambda: Path.home() / ".gemini")
    cursor_dir: Path = field(default_factory=lambda: Path.home() / ".cursor")
    handoff_dir: str = ".ctxtop/handoffs"

@dataclass(frozen=True)
class CtxtopConfig:
    workspace_root: Path
    ui: UiConfig = field(default_factory=UiConfig)
    alerts: AlertConfig = field(default_factory=AlertConfig)
    paths: PathsConfig = field(default_factory=PathsConfig)
    config_file: Path | None = None

def _strip_comment(val: str) -> str:
    q, esc = None, False
    for i, ch in enumerate(val):
        if esc:
            esc = False; continue
        if ch == "\\" and q == '"':
            esc = True; continue
        if ch in ('"', "'"):
            q = ch if q is None else (None if q == ch else q)
        elif ch == "#" and q is None:
            return val[:i].strip()
    return val.strip()

def _parse_toml_fallback(text: str) -> dict[str, Any]:
    data: dict[str, Any] = {}
    cur = data
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i].strip(); i += 1
        if not raw or raw.startswith("#"):
            continue
        m = re.match(r"^\[([A-Za-z0-9_.-]+)\]\s*(?:#.*)?$", raw)
        if m:
            node = data
            for part in m.group(1).split("."):
                node = node.setdefault(part, {})
            cur = node
            continue
        if "=" not in raw:
            continue
        k, v = raw.split("=", 1)
        k, v = k.strip().strip('"').strip("'"), v.strip()
        if v.startswith("[") and not v.rstrip().endswith("]"):
            buf = [v]
            while i < len(lines):
                nxt = _strip_comment(lines[i].strip()); i += 1
                if nxt:
                    buf.append(nxt)
                    if nxt.endswith("]"):
                        break
            v = " ".join(buf)
        else:
            v = _strip_comment(v)
        if v in ("true", "false"):
            cur[k] = (v == "true")
        elif re.fullmatch(r"-?\d+", v):
            cur[k] = int(v)
        elif re.fullmatch(r"-?\d+\.\d+", v):
            cur[k] = float(v)
        else:
            try:
                cur[k] = ast.literal_eval(v)
            except Exception:
                cur[k] = v.strip('"').strip("'")
    return data

def parse_toml(text: str) -> dict[str, Any]:
    return tomllib.loads(text) if tomllib is not None else _parse_toml_fallback(text)

def load_config(workspace_root: Path | None = None) -> CtxtopConfig:
    root = (workspace_root or Path.cwd()).resolve()
    cfg_path = root / ".ctxtop.toml"
    if not cfg_path.is_file():
        return CtxtopConfig(workspace_root=root)
    raw = parse_toml(cfg_path.read_text(encoding="utf-8"))
    ui, al, pt = raw.get("ui", {}), raw.get("alerts", {}), raw.get("paths", {})
    dp = PathsConfig()
    def _p(key: str, default: Path) -> Path:
        return Path(pt[key]).expanduser().resolve() if pt.get(key) else default
    return CtxtopConfig(
        workspace_root=root,
        config_file=cfg_path,
        ui=UiConfig(
            refresh_seconds=max(0.25, float(ui.get("refresh_seconds", 1.5))),
            max_sessions=max(1, int(ui.get("max_sessions", 25))),
            active_window_minutes=max(1, int(ui.get("active_window_minutes", 15))),
            default_sort=str(ui.get("default_sort", "context")).lower(),
            sparkline_samples=min(60, max(1, int(ui.get("sparkline_samples", 8)))),
        ),
        alerts=AlertConfig(
            context_warn_pct=float(al.get("context_warn_pct", 70.0)),
            context_critical_pct=float(al.get("context_critical_pct", 85.0)),
            mcp_bloat_warn_tokens=int(al.get("mcp_bloat_warn_tokens", 12000)),
            burn_usd_per_hour_warn=float(al.get("burn_usd_per_hour_warn", 15.0)),
        ),
        paths=PathsConfig(
            claude_dir=_p("claude_dir", dp.claude_dir),
            codex_dir=_p("codex_dir", dp.codex_dir),
            gemini_dir=_p("gemini_dir", dp.gemini_dir),
            cursor_dir=_p("cursor_dir", dp.cursor_dir),
            handoff_dir=str(pt.get("handoff_dir", dp.handoff_dir)),
        ),
    )
