import os
import time
import uuid
from contextlib import contextmanager
from typing import Any, Dict, Generator, Optional
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import get_logger
from app.database.models.governance import LLMUsageMetric

logger = get_logger(__name__)

# Approximate USD per 1M tokens for Gemini models
_MODEL_PRICING_PER_1M: Dict[str, tuple[float, float]] = {
    "gemini-3.1-flash-lite": (0.075, 0.30),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-1.5-flash": (0.075, 0.30),
    "gemini-1.5-pro": (1.25, 5.00),
}


def estimate_cost_usd(model_name: str, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate USD cost for a Gemini LLM call."""
    in_rate, out_rate = _MODEL_PRICING_PER_1M.get(model_name, (0.15, 0.60))
    cost = (prompt_tokens / 1_000_000.0) * in_rate + (completion_tokens / 1_000_000.0) * out_rate
    return round(cost, 8)


class AgentIterationMonitor:
    """Enforces maximum agent iteration bounds per turn/run."""

    def __init__(self, max_iterations: Optional[int] = None):
        self.max_iterations = max_iterations or settings.MAX_AGENT_ITERATIONS
        self.iterations = 0

    def step(self, agent_name: str) -> int:
        self.iterations += 1
        if self.iterations > self.max_iterations:
            raise RuntimeError(
                f"Agent '{agent_name}' exceeded MAX_AGENT_ITERATIONS={self.max_iterations}."
            )
        return self.iterations


def configure_observability() -> None:
    """Configure LangSmith or Langfuse environment hooks if enabled."""
    if settings.OBSERVABILITY_PROVIDER == "langsmith" and settings.LANGSMITH_API_KEY:
        os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
        os.environ.setdefault("LANGCHAIN_API_KEY", settings.LANGSMITH_API_KEY)
        os.environ.setdefault("LANGCHAIN_PROJECT", settings.LANGSMITH_PROJECT)
        logger.info(f"LangSmith observability enabled for project '{settings.LANGSMITH_PROJECT}'.")
    elif settings.OBSERVABILITY_PROVIDER == "langfuse" and settings.LANGFUSE_PUBLIC_KEY:
        logger.info(f"Langfuse observability configured at host '{settings.LANGFUSE_HOST}'.")
    else:
        logger.debug("External LLM observability provider is disabled (OBSERVABILITY_PROVIDER=none).")


# Governance thresholds
DAILY_AI_COST_THRESHOLD_USD = 50.0
TOKEN_THRESHOLD_PER_CALL = 2000
AGENT_ITERATION_THRESHOLD = 7


def evaluate_governance_thresholds(
    rows: list[LLMUsageMetric],
) -> Dict[str, Any]:
    """Evaluate configured governance thresholds across recorded LLM usage metrics."""
    from datetime import datetime, timezone

    today_utc = datetime.now(timezone.utc).date()
    daily_cost = round(
        sum(
            r.estimated_cost_usd
            for r in rows
            if r.created_at and r.created_at.date() == today_utc
        ),
        6,
    )
    high_token_calls = [r.id for r in rows if r.total_tokens >= TOKEN_THRESHOLD_PER_CALL]
    high_iter_calls = [r.id for r in rows if r.iterations > AGENT_ITERATION_THRESHOLD]

    alerts: list[Dict[str, Any]] = []
    if daily_cost >= DAILY_AI_COST_THRESHOLD_USD:
        alerts.append({
            "type": "daily_cost_exceeded",
            "threshold": DAILY_AI_COST_THRESHOLD_USD,
            "actual": daily_cost,
            "unit": "usd_per_day",
        })
    if high_token_calls:
        alerts.append({
            "type": "token_threshold_exceeded",
            "threshold": TOKEN_THRESHOLD_PER_CALL,
            "count": len(high_token_calls),
            "unit": "tokens_per_call",
        })
    if high_iter_calls:
        alerts.append({
            "type": "iteration_threshold_exceeded",
            "threshold": AGENT_ITERATION_THRESHOLD,
            "count": len(high_iter_calls),
            "unit": "iterations_per_execution",
        })

    return {
        "thresholds": {
            "daily_cost_usd": DAILY_AI_COST_THRESHOLD_USD,
            "tokens_per_call": TOKEN_THRESHOLD_PER_CALL,
            "iterations_per_execution": AGENT_ITERATION_THRESHOLD,
        },
        "daily_cost_usd": daily_cost,
        "alerts": alerts,
    }


def record_llm_usage(
    db: Optional[Session],
    agent_name: str,
    model_name: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    iterations: int = 1,
    latency_ms: float = 0.0,
    session_id: Optional[str] = None,
    status_str: str = "success",
) -> Optional[LLMUsageMetric]:
    """Record token usage, cost, iterations, and latency to logs and database."""
    total_tokens = prompt_tokens + completion_tokens
    cost = estimate_cost_usd(model_name, prompt_tokens, completion_tokens)
    logger.info(
        f"LLM_METRIC agent={agent_name} model={model_name} tokens={total_tokens} "
        f"cost_usd={cost:.6f} iter={iterations} latency_ms={latency_ms:.1f} status={status_str}"
    )
    if total_tokens >= TOKEN_THRESHOLD_PER_CALL:
        logger.warning(
            f"GOVERNANCE_ALERT token_threshold_exceeded agent={agent_name} tokens={total_tokens} >= {TOKEN_THRESHOLD_PER_CALL}"
        )
    if iterations > AGENT_ITERATION_THRESHOLD:
        logger.warning(
            f"GOVERNANCE_ALERT iteration_threshold_exceeded agent={agent_name} iterations={iterations} > {AGENT_ITERATION_THRESHOLD}"
        )
    if db is None:
        return None
    try:
        metric = LLMUsageMetric(
            id=str(uuid.uuid4()),
            session_id=session_id,
            agent_name=agent_name,
            model_name=model_name,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            estimated_cost_usd=cost,
            iterations=iterations,
            latency_ms=latency_ms,
            status=status_str,
        )
        db.add(metric)
        db.commit()
        db.refresh(metric)
        return metric
    except Exception as exc:
        logger.warning(f"Failed to persist LLM usage metric: {exc}")
        try:
            db.rollback()
        except Exception:
            pass
        return None


@contextmanager
def track_agent_execution(
    agent_name: str,
    session_id: Optional[str] = None,
    db: Optional[Session] = None,
) -> Generator[Dict[str, Any], None, None]:
    """Context manager measuring latency and recording LLM usage metadata."""
    start = time.perf_counter()
    ctx: Dict[str, Any] = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "iterations": 1,
        "model_name": settings.GEMINI_MODEL,
        "status": "success",
    }
    try:
        yield ctx
    except Exception:
        ctx["status"] = "error"
        raise
    finally:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        record_llm_usage(
            db=db,
            agent_name=agent_name,
            model_name=ctx["model_name"],
            prompt_tokens=ctx["prompt_tokens"],
            completion_tokens=ctx["completion_tokens"],
            iterations=ctx["iterations"],
            latency_ms=elapsed_ms,
            session_id=session_id,
            status_str=ctx["status"],
        )


def build_trace_event(
    event_type: str,
    node_or_agent: str,
    status: str = "success",
    duration_ms: float = 0.0,
    attempts: int = 1,
    prompt_tokens: Optional[int] = None,
    completion_tokens: Optional[int] = None,
    tokens_available: Optional[bool] = None,
    error_category: Optional[str] = None,
    summary: str = "",
    error: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a sanitized, checkpoint-safe execution trace entry without secrets or prompt text."""
    from datetime import datetime, timezone

    has_tokens = (
        tokens_available
        if tokens_available is not None
        else (prompt_tokens is not None or completion_tokens is not None)
    )
    event = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "component": node_or_agent,
        "status": status,
        "duration_ms": round(duration_ms, 2),
        "attempts": attempts,
        "prompt_tokens": prompt_tokens if has_tokens else None,
        "completion_tokens": completion_tokens if has_tokens else None,
        "tokens_available": bool(has_tokens),
        "error_category": error_category,
        "summary": summary[:240] if summary else "",
        "error": error[:200] if error else None,
    }
    token_str = (
        str((prompt_tokens or 0) + (completion_tokens or 0))
        if has_tokens
        else "unavailable"
    )
    logger.info(
        f"AGENT_TRACE type={event_type} component={node_or_agent} status={status} "
        f"duration_ms={event['duration_ms']} attempts={attempts} tokens={token_str}"
        + (f" error_category={error_category}" if error_category else "")
    )
    return event
