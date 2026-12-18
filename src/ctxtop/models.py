"""Typed immutable data models for agent processes, sessions, MCP overhead, and dashboard snapshots."""
from __future__ import annotations
from dataclasses import asdict, dataclass, field
from typing import Any

@dataclass(frozen=True)
class ModelPricing:
    model_prefix: str
    context_window: int
    input_per_mtok: float
    output_per_mtok: float
    cache_read_per_mtok: float
    cache_write_per_mtok: float

@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_read_tokens + self.cache_write_tokens

    @property
    def current_context_tokens(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.cache_write_tokens

@dataclass(frozen=True)
class ContextAttribution:
    conversation_tokens: int = 0
    tool_output_tokens: int = 0
    mcp_schema_tokens: int = 0

@dataclass(frozen=True)
class AgentProcess:
    pid: int
    agent: str
    command: str
    rss_mb: float = 0.0
    cpu_pct: float = 0.0
    cwd: str = ""

@dataclass(frozen=True)
class McpServerOverhead:
    name: str
    source_file: str
    command: str
    tool_count: int
    estimated_tokens: int
    probe_method: str  # "live_probe" | "heuristic"
    warning: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    agent: str
    model: str
    cwd: str
    log_path: str
    started_at: str
    updated_at: str
    is_active: bool
    turn_count: int
    usage: TokenUsage
    latest_turn_context: int
    context_window: int
    context_fill_pct: float
    estimated_cost_usd: float
    burn_tokens_per_min: float
    burn_usd_per_hour: float
    attribution: ContextAttribution = field(default_factory=ContextAttribution)
    top_tools: tuple[tuple[str, int], ...] = ()
    touched_files: tuple[str, ...] = ()
    initial_prompt: str = ""
    recent_errors: tuple[str, ...] = ()
    alerts: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["context_fill_pct"] = round(self.context_fill_pct, 2)
        d["estimated_cost_usd"] = round(self.estimated_cost_usd, 4)
        d["burn_tokens_per_min"] = round(self.burn_tokens_per_min, 1)
        d["burn_usd_per_hour"] = round(self.burn_usd_per_hour, 3)
        d["top_tools"] = [{"tool": k, "calls": v} for k, v in self.top_tools]
        return d

@dataclass(frozen=True)
class DashboardSnapshot:
    generated_at: str
    processes: tuple[AgentProcess, ...]
    sessions: tuple[SessionRecord, ...]
    mcp_servers: tuple[McpServerOverhead, ...]
    total_cost_usd: float
    total_burn_tokens_per_min: float
    total_burn_usd_per_hour: float
    total_mcp_schema_tokens: int
    active_session_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "active_session_count": self.active_session_count,
            "total_cost_usd": round(self.total_cost_usd, 4),
            "total_burn_tokens_per_min": round(self.total_burn_tokens_per_min, 1),
            "total_burn_usd_per_hour": round(self.total_burn_usd_per_hour, 3),
            "total_mcp_schema_tokens": self.total_mcp_schema_tokens,
            "processes": [asdict(p) for p in self.processes],
            "sessions": [s.to_dict() for s in self.sessions],
            "mcp_servers": [m.to_dict() for m in self.mcp_servers],
        }
