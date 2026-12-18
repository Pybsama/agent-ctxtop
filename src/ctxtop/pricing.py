"""Model context-window catalog, exact token pricing, and burn-rate calculations."""
from __future__ import annotations
from ctxtop.models import ModelPricing, TokenUsage

MODEL_CATALOG: tuple[ModelPricing, ...] = (
    ModelPricing("claude-opus-4", 200_000, 15.00, 75.00, 1.50, 18.75),
    ModelPricing("claude-sonnet-4", 200_000, 3.00, 15.00, 0.30, 3.75),
    ModelPricing("claude-3-7-sonnet", 200_000, 3.00, 15.00, 0.30, 3.75),
    ModelPricing("claude-haiku-4", 200_000, 0.80, 4.00, 0.08, 1.00),
    ModelPricing("gpt-5.3-codex", 200_000, 2.50, 10.00, 0.25, 2.50),
    ModelPricing("gpt-5.2-codex", 200_000, 2.00, 8.00, 0.20, 2.00),
    ModelPricing("gpt-5", 200_000, 2.50, 10.00, 0.25, 2.50),
    ModelPricing("codex-mini", 200_000, 1.50, 6.00, 0.375, 1.50),
    ModelPricing("o3", 200_000, 2.00, 8.00, 0.50, 2.00),
    ModelPricing("gpt-4.1", 1_000_000, 2.00, 8.00, 0.50, 2.00),
    ModelPricing("gemini-2.5-pro", 1_000_000, 1.25, 10.00, 0.3125, 1.25),
    ModelPricing("gemini-2.5-flash", 1_000_000, 0.15, 0.60, 0.0375, 0.15),
    ModelPricing("gemini-3", 1_000_000, 1.50, 10.00, 0.375, 1.50),
)
FALLBACK_PRICING = ModelPricing("unknown", 200_000, 3.00, 15.00, 0.30, 3.75)

def lookup_pricing(model_name: str) -> ModelPricing:
    norm = (model_name or "").strip().lower()
    for spec in MODEL_CATALOG:
        if norm.startswith(spec.model_prefix) or spec.model_prefix in norm:
            return spec
    return FALLBACK_PRICING

def estimate_cost_usd(usage: TokenUsage, model_name: str) -> float:
    s = lookup_pricing(model_name)
    return (
        (usage.input_tokens * s.input_per_mtok)
        + (usage.output_tokens * s.output_per_mtok)
        + (usage.cache_read_tokens * s.cache_read_per_mtok)
        + (usage.cache_write_tokens * s.cache_write_per_mtok)
    ) / 1_000_000.0

def compute_context_fill_pct(latest_context_tokens: int, model_name: str) -> tuple[int, float]:
    window = max(1, lookup_pricing(model_name).context_window)
    return window, min(100.0, (max(0, latest_context_tokens) / window) * 100.0)

def compute_burn_rates(usage: TokenUsage, cost_usd: float, duration_seconds: float) -> tuple[float, float]:
    secs = max(30.0, duration_seconds)
    return (usage.total_tokens / secs) * 60.0, (cost_usd / secs) * 3600.0

def estimate_text_tokens(text: str) -> int:
    return 0 if not text else max(1, (len(text) + 3) // 4)
