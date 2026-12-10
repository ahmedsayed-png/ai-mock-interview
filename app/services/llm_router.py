"""Centralized Multi-API-Key Router, Provider Adapters, Quota-Group Coordinator & Token Budget Manager."""

import hashlib
import json
import random
import re
import threading
import time
import uuid
import weakref
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import settings
from app.core.logging import get_logger
from app.core.observability import estimate_cost_usd
from app.services.agent_activity_service import (
    AgentActivityEventType,
    AgentActivityService,
    get_active_trace_context,
    sanitize_summary,
)

logger = get_logger(__name__)

_KEY_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z\-_]{10,}|sk-[0-9A-Za-z\-_]{12,})")


def mask_api_key(secret: str) -> str:
    """Return a non-reversible masked preview (e.g., 'AIza...wxyz') for safe display."""
    s = (secret or "").strip()
    if len(s) <= 8:
        return "****"
    return f"{s[:4]}...{s[-4:]}"


def sanitize_secret_text(text: str, registered_secrets: Optional[List[str]] = None) -> str:
    """Strip any raw API keys or secrets from error messages and logs."""
    cleaned = str(text or "")
    for sec in registered_secrets or []:
        if sec and len(sec) >= 6 and sec in cleaned:
            cleaned = cleaned.replace(sec, "[REDACTED_KEY]")
    cleaned = _KEY_SECRET_RE.sub("[REDACTED_KEY]", cleaned)
    return sanitize_summary(cleaned, max_len=280) or ""


@dataclass(frozen=True)
class ModelCapabilityProfile:
    """Capabilities and pricing profile for a provider model."""

    provider: str
    model: str
    supports_structured_output: bool = True
    supports_tool_calling: bool = True
    context_window: int = 128000


MODEL_CAPABILITIES: Dict[Tuple[str, str], ModelCapabilityProfile] = {
    ("gemini", "gemini-3.1-flash-lite"): ModelCapabilityProfile("gemini", "gemini-3.1-flash-lite", True, True, 1000000),
    ("gemini", "gemini-2.5-flash"): ModelCapabilityProfile("gemini", "gemini-2.5-flash", True, True, 1000000),
    ("gemini", "gemini-2.0-flash"): ModelCapabilityProfile("gemini", "gemini-2.0-flash", True, True, 1000000),
    ("gemini", "gemini-1.5-flash"): ModelCapabilityProfile("gemini", "gemini-1.5-flash", True, True, 1000000),
    ("gemini", "gemini-1.5-pro"): ModelCapabilityProfile("gemini", "gemini-1.5-pro", True, True, 2000000),
    ("openai", "gpt-4o-mini"): ModelCapabilityProfile("openai", "gpt-4o-mini", True, True, 128000),
    ("openai", "gpt-4o"): ModelCapabilityProfile("openai", "gpt-4o", True, True, 128000),
}


def get_model_capability(provider: str, model: str) -> ModelCapabilityProfile:
    """Return capability profile for (provider, model), defaulting safely for known providers."""
    if (provider, model) in MODEL_CAPABILITIES:
        return MODEL_CAPABILITIES[(provider, model)]
    return ModelCapabilityProfile(provider=provider, model=model, supports_structured_output=True, supports_tool_calling=True)


class LLMProviderAdapter(ABC):
    """Common adapter interface for LangChain chat model providers."""

    provider_name: str

    @abstractmethod
    def build_model(self, api_key: str, model: str, temperature: float = 0.2) -> BaseChatModel:
        """Instantiate a LangChain BaseChatModel for the given credential and model."""


class GeminiProviderAdapter(LLMProviderAdapter):
    provider_name = "gemini"

    def build_model(self, api_key: str, model: str, temperature: float = 0.2) -> BaseChatModel:
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=api_key,
            temperature=temperature,
        )


class OpenAIProviderAdapter(LLMProviderAdapter):
    provider_name = "openai"

    def build_model(self, api_key: str, model: str, temperature: float = 0.2) -> BaseChatModel:
        try:
            from langchain_openai import ChatOpenAI  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "langchain-openai is not installed; cannot instantiate OpenAI fallback model."
            ) from exc
        return ChatOpenAI(model=model, api_key=api_key, temperature=temperature)


PROVIDER_ADAPTERS: Dict[str, LLMProviderAdapter] = {
    "gemini": GeminiProviderAdapter(),
    "openai": OpenAIProviderAdapter(),
}


@dataclass
class QuotaGroupState:
    """Tracks shared quota pool state across keys belonging to the same account/project."""

    quota_group: str
    provider: str
    cooldown_until: float = 0.0
    exhausted: bool = False
    estimated_tokens_used: int = 0
    configured_token_budget: Optional[int] = None
    last_error: Optional[str] = None


@dataclass
class ManagedKeyState:
    """Runtime health, budget, and usage metadata for a single managed API key (secret stored separately)."""

    key_id: str
    provider: str
    model: str
    quota_group: str
    masked_preview: str
    enabled: bool = True
    health_status: str = "healthy"  # healthy | degraded | cooldown | disabled | exhausted
    estimated_tokens_used: int = 0
    prompt_tokens_used: int = 0
    completion_tokens_used: int = 0
    configured_token_budget: Optional[int] = None
    quota_source: str = "unknown"  # unknown | local_budget | provider_reported
    requests_count: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    rate_limit_count: int = 0
    last_used_at: Optional[datetime] = None
    cooldown_until: float = 0.0
    last_error: Optional[str] = None
    total_latency_ms: float = 0.0
    estimated_cost_usd: float = 0.0
    daily_usage_estimate: int = 0
    warning_emitted_pct: float = 0.0

    @property
    def avg_latency_ms(self) -> float:
        if self.successful_requests <= 0:
            return 0.0
        return round(self.total_latency_ms / self.successful_requests, 2)

    @property
    def success_rate(self) -> float:
        if self.requests_count <= 0:
            return 100.0
        return round((self.successful_requests / self.requests_count) * 100.0, 1)

    @property
    def estimated_tokens_remaining(self) -> Optional[int]:
        if self.configured_token_budget is None or self.configured_token_budget <= 0:
            return None
        return max(0, self.configured_token_budget - self.estimated_tokens_used)

    @property
    def utilization_pct(self) -> Optional[float]:
        if self.configured_token_budget is None or self.configured_token_budget <= 0:
            return None
        return round((self.estimated_tokens_used / self.configured_token_budget) * 100.0, 2)

    def to_safe_dict(self) -> Dict[str, Any]:
        now_mono = time.monotonic()
        cd_remaining = max(0.0, round(self.cooldown_until - now_mono, 1)) if self.cooldown_until > now_mono else 0.0
        return {
            "key_id": self.key_id,
            "masked_preview": self.masked_preview,
            "provider": self.provider,
            "model": self.model,
            "quota_group": self.quota_group,
            "enabled": self.enabled,
            "health_status": "cooldown" if cd_remaining > 0 and self.enabled else self.health_status,
            "requests_count": self.requests_count,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "rate_limit_count": self.rate_limit_count,
            "success_rate": self.success_rate,
            "prompt_tokens_used": self.prompt_tokens_used,
            "completion_tokens_used": self.completion_tokens_used,
            "estimated_tokens_used": self.estimated_tokens_used,
            "configured_token_budget": self.configured_token_budget,
            "estimated_tokens_remaining": self.estimated_tokens_remaining,
            "utilization_pct": self.utilization_pct,
            "quota_source": self.quota_source,
            "avg_latency_ms": self.avg_latency_ms,
            "estimated_cost_usd": round(self.estimated_cost_usd, 6),
            "daily_usage_estimate": self.daily_usage_estimate,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "cooldown_remaining_seconds": cd_remaining,
            "last_error": self.last_error,
        }


def classify_router_error(exc: BaseException) -> str:
    """Classify provider exceptions into auth_error | invalid_request | rate_limit | transient."""
    cls_name = type(exc).__name__.lower()
    msg = str(exc).lower()

    if any(m in msg or m in cls_name for m in ("api key not valid", "invalid api key", "permissiondenied", "401", "403", "unauthorized", "unauthenticated")):
        return "auth_error"
    if any(m in msg or m in cls_name for m in ("quota", "resourceexhausted", "resource_exhausted", "429", "rate limit", "too many requests")):
        return "rate_limit"
    if any(m in msg or m in cls_name for m in ("400", "bad request", "invalidargument", "validationerror")):
        return "invalid_request"
    return "transient"


class NoEligibleAPIKeyError(RuntimeError):
    """Raised when no enabled, healthy, compatible API key or provider is available."""


class LLMKeyRouter:
    """Thread-safe Multi-API-Key Router, Quota-Group Coordinator & Token Budget Manager."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._secrets: Dict[str, str] = {}
        self._keys: Dict[str, ManagedKeyState] = {}
        self._quota_groups: Dict[str, QuotaGroupState] = {}
        self._usage_by_agent: Dict[str, Dict[str, int]] = {}
        self._usage_by_provider: Dict[str, Dict[str, Any]] = {}
        self._usage_by_session: Dict[str, Dict[str, int]] = {}
        self._routing_events: List[Dict[str, Any]] = []
        self._failover_count: int = 0
        self._total_prompt_tokens: int = 0
        self._total_completion_tokens: int = 0
        self._total_cost_usd: float = 0.0

        self.warning_pct: float = float(settings.LLM_BUDGET_WARNING_PCT)
        self.critical_pct: float = float(settings.LLM_BUDGET_CRITICAL_PCT)
        self.stop_pct: float = float(settings.LLM_BUDGET_STOP_PCT)
        self.max_retries: int = max(1, int(settings.RETRY_MAX_ATTEMPTS))
        self.cooldown_seconds: float = float(settings.LLM_KEY_COOLDOWN_SECONDS)
        self.provider_priority: List[str] = [
            p.strip().lower() for p in settings.LLM_PROVIDER_PRIORITY.split(",") if p.strip()
        ] or ["gemini"]
        self.model_fallback_order: List[str] = [
            m.strip() for m in settings.LLM_MODEL_FALLBACK_ORDER.split(",") if m.strip()
        ] or [settings.GEMINI_MODEL]

        self.reload_from_settings()

    def reload_from_settings(self) -> None:
        """Load and validate configured keys and quota groups from environment settings."""
        with self._lock:
            self._secrets.clear()
            self._keys.clear()
            self._quota_groups.clear()

            seen_secrets: set[str] = set()
            default_budget = settings.LLM_DEFAULT_KEY_TOKEN_BUDGET or None

            # 1. Structured JSON key definitions (optional)
            if settings.GEMINI_API_KEYS_CONFIG_JSON.strip():
                try:
                    entries = json.loads(settings.GEMINI_API_KEYS_CONFIG_JSON)
                    if isinstance(entries, list):
                        for idx, entry in enumerate(entries):
                            if not isinstance(entry, dict):
                                continue
                            raw_key = str(entry.get("api_key") or "").strip()
                            if not raw_key or raw_key in seen_secrets:
                                continue
                            seen_secrets.add(raw_key)
                            provider = str(entry.get("provider") or "gemini").strip().lower()
                            model = str(entry.get("model") or settings.GEMINI_MODEL).strip()
                            key_id = str(entry.get("key_id") or f"{provider}-key-{idx + 1}").strip()
                            quota_group = str(entry.get("quota_group") or f"{provider}-default").strip()
                            budget = entry.get("token_budget") or default_budget
                            self._register_key(
                                key_id=key_id,
                                api_key=raw_key,
                                provider=provider,
                                model=model,
                                quota_group=quota_group,
                                enabled=bool(entry.get("enabled", True)),
                                token_budget=int(budget) if budget else None,
                            )
                except Exception as exc:
                    logger.warning(f"Invalid GEMINI_API_KEYS_CONFIG_JSON ignored: {exc}")

            # 2. Comma-separated GEMINI_API_KEYS + primary GEMINI_API_KEY
            gemini_candidates: List[str] = []
            if settings.GEMINI_API_KEY and settings.GEMINI_API_KEY.strip():
                gemini_candidates.append(settings.GEMINI_API_KEY.strip())
            if settings.GEMINI_API_KEYS and settings.GEMINI_API_KEYS.strip():
                for k in settings.GEMINI_API_KEYS.split(","):
                    if k.strip():
                        gemini_candidates.append(k.strip())

            for idx, raw_key in enumerate(gemini_candidates):
                if raw_key in seen_secrets:
                    continue
                seen_secrets.add(raw_key)
                # Note: By default multiple Gemini keys without explicit quota_group are treated conservatively
                # as sharing 'gemini-shared-pool' unless separated in GEMINI_API_KEYS_CONFIG_JSON.
                self._register_key(
                    key_id=f"gemini-key-{len(self._keys) + 1}",
                    api_key=raw_key,
                    provider="gemini",
                    model=settings.GEMINI_MODEL,
                    quota_group="gemini-shared-pool" if idx > 0 and not settings.GEMINI_API_KEYS_CONFIG_JSON else "gemini-default",
                    enabled=True,
                    token_budget=default_budget,
                )

            # 3. Optional OpenAI keys for genuine independent multi-provider fallback
            openai_candidates: List[str] = []
            if settings.OPENAI_API_KEY and settings.OPENAI_API_KEY.strip():
                openai_candidates.append(settings.OPENAI_API_KEY.strip())
            if settings.OPENAI_API_KEYS and settings.OPENAI_API_KEYS.strip():
                for k in settings.OPENAI_API_KEYS.split(","):
                    if k.strip():
                        openai_candidates.append(k.strip())

            for idx, raw_key in enumerate(openai_candidates):
                if raw_key in seen_secrets:
                    continue
                seen_secrets.add(raw_key)
                self._register_key(
                    key_id=f"openai-key-{idx + 1}",
                    api_key=raw_key,
                    provider="openai",
                    model=settings.OPENAI_MODEL,
                    quota_group=f"openai-pool-{idx + 1}",
                    enabled=True,
                    token_budget=default_budget,
                )

            logger.info(
                f"LLMKeyRouter initialized with {len(self._keys)} managed key(s) across "
                f"{len(self._quota_groups)} quota group(s)."
            )

    def _register_key(
        self,
        *,
        key_id: str,
        api_key: str,
        provider: str,
        model: str,
        quota_group: str,
        enabled: bool = True,
        token_budget: Optional[int] = None,
    ) -> None:
        self._secrets[key_id] = api_key
        self._keys[key_id] = ManagedKeyState(
            key_id=key_id,
            provider=provider,
            model=model,
            quota_group=quota_group,
            masked_preview=mask_api_key(api_key),
            enabled=enabled,
            health_status="healthy" if enabled else "disabled",
            configured_token_budget=token_budget,
            quota_source="local_budget" if token_budget else "unknown",
        )
        if quota_group not in self._quota_groups:
            self._quota_groups[quota_group] = QuotaGroupState(
                quota_group=quota_group,
                provider=provider,
                configured_token_budget=token_budget,
            )

    def register_key_for_test(
        self,
        *,
        key_id: str,
        api_key: str,
        provider: str = "gemini",
        model: str = "gemini-3.1-flash-lite",
        quota_group: str = "test-pool",
        enabled: bool = True,
        token_budget: Optional[int] = None,
    ) -> None:
        """Register or replace a key in-memory (primarily for unit/integration tests)."""
        with self._lock:
            self._register_key(
                key_id=key_id,
                api_key=api_key,
                provider=provider,
                model=model,
                quota_group=quota_group,
                enabled=enabled,
                token_budget=token_budget,
            )

    def _emit_routing_event(
        self,
        *,
        event_type: AgentActivityEventType,
        agent_name: str,
        key_state: Optional[ManagedKeyState] = None,
        provider: Optional[str] = None,
        model: Optional[str] = None,
        status: str = "completed",
        action_name: str = "",
        decision_summary: Optional[str] = None,
        safe_output_summary: Optional[str] = None,
        duration_ms: Optional[float] = None,
        error_code: Optional[str] = None,
    ) -> None:
        now = datetime.now(timezone.utc)
        ev_dict = {
            "event_id": str(uuid.uuid4()),
            "event_type": event_type.value,
            "agent_name": agent_name,
            "key_id": key_state.key_id if key_state else None,
            "provider": provider or (key_state.provider if key_state else None),
            "model": model or (key_state.model if key_state else None),
            "quota_group": key_state.quota_group if key_state else None,
            "status": status,
            "action_name": action_name or event_type.value,
            "decision_summary": sanitize_secret_text(decision_summary or "", list(self._secrets.values())),
            "safe_output_summary": sanitize_secret_text(safe_output_summary or "", list(self._secrets.values())),
            "duration_ms": duration_ms,
            "error_code": error_code,
            "created_at": now.isoformat(),
        }
        with self._lock:
            self._routing_events.append(ev_dict)
            if len(self._routing_events) > 250:
                self._routing_events = self._routing_events[-250:]

        ctx = get_active_trace_context()
        if ctx and ctx.get("session_id"):
            AgentActivityService.emit(
                session_id=ctx["session_id"],
                trace_id=ctx.get("trace_id"),
                parent_event_id=ctx.get("parent_event_id"),
                agent_name=agent_name,
                node_name=f"llm_router:{ev_dict['provider'] or 'none'}",
                event_type=event_type,
                action_name=ev_dict["action_name"],
                status=status,
                safe_input_summary=f"key={ev_dict['key_id']} model={ev_dict['model']}",
                safe_output_summary=ev_dict["safe_output_summary"],
                decision_summary=ev_dict["decision_summary"],
                duration_ms=duration_ms,
                error_code=error_code,
            )

    def select_key(
        self,
        *,
        agent_name: str,
        preferred_model: Optional[str] = None,
        requires_structured_output: bool = False,
        requires_tool_calling: bool = False,
        excluded_key_ids: Optional[set[str]] = None,
        excluded_quota_groups: Optional[set[str]] = None,
    ) -> ManagedKeyState:
        """Select the least-utilized eligible API key compatible with model/provider constraints."""
        now_mono = time.monotonic()
        excluded_keys = excluded_key_ids or set()
        excluded_groups = excluded_quota_groups or set()

        with self._lock:
            eligible: List[Tuple[Tuple[int, float, int, float, int], ManagedKeyState]] = []
            for ks in self._keys.values():
                if not ks.enabled or ks.key_id in excluded_keys or ks.quota_group in excluded_groups:
                    continue
                if ks.health_status in ("disabled", "exhausted"):
                    continue
                if ks.cooldown_until > now_mono:
                    continue

                qg = self._quota_groups.get(ks.quota_group)
                if qg and (qg.exhausted or qg.cooldown_until > now_mono):
                    continue

                util_pct = ks.utilization_pct
                if util_pct is not None and util_pct >= self.stop_pct:
                    ks.health_status = "exhausted" if util_pct >= 100.0 else "degraded"
                    continue

                # Capability compatibility check
                cap = get_model_capability(ks.provider, preferred_model or ks.model)
                if requires_structured_output and not cap.supports_structured_output:
                    continue
                if requires_tool_calling and not cap.supports_tool_calling:
                    continue

                prov_rank = (
                    self.provider_priority.index(ks.provider)
                    if ks.provider in self.provider_priority
                    else 99
                )
                util_score = util_pct if util_pct is not None else float(ks.estimated_tokens_used)
                fail_rate = (ks.failed_requests / ks.requests_count) if ks.requests_count > 0 else 0.0
                score_tuple = (
                    prov_rank,
                    util_score,
                    ks.rate_limit_count,
                    fail_rate + (ks.avg_latency_ms / 100000.0),
                    ks.requests_count,
                )
                eligible.append((score_tuple, ks))

            if not eligible:
                raise NoEligibleAPIKeyError(
                    "No eligible LLM API key or fallback provider is currently available."
                )

            eligible.sort(key=lambda pair: pair[0])
            chosen = eligible[0][1]

        self._emit_routing_event(
            event_type=AgentActivityEventType.API_KEY_SELECTED,
            agent_name=agent_name,
            key_state=chosen,
            action_name=f"Selected {chosen.key_id} ({chosen.provider}/{chosen.model})",
            decision_summary=(
                f"Selected least-utilized eligible key '{chosen.key_id}' in quota group "
                f"'{chosen.quota_group}' (requests={chosen.requests_count}, tokens={chosen.estimated_tokens_used})."
            ),
        )
        return chosen

    def build_model_for_key(
        self,
        key_state: ManagedKeyState,
        temperature: float = 0.2,
        model_override: Optional[str] = None,
    ) -> BaseChatModel:
        with self._lock:
            secret = self._secrets.get(key_state.key_id)
        if not secret:
            raise NoEligibleAPIKeyError(f"Secret for key '{key_state.key_id}' is unavailable.")
        adapter = PROVIDER_ADAPTERS.get(key_state.provider)
        if not adapter:
            raise NoEligibleAPIKeyError(f"No provider adapter registered for '{key_state.provider}'.")
        return adapter.build_model(
            api_key=secret,
            model=model_override or key_state.model,
            temperature=temperature,
        )

    def get_langchain_model(
        self,
        agent_name: str,
        temperature: float = 0.2,
        preferred_model: Optional[str] = None,
        requires_structured_output: bool = False,
        requires_tool_calling: bool = False,
    ) -> BaseChatModel:
        """Select an eligible key and return a configured LangChain BaseChatModel."""
        ks = self.select_key(
            agent_name=agent_name,
            preferred_model=preferred_model,
            requires_structured_output=requires_structured_output,
            requires_tool_calling=requires_tool_calling,
        )
        model_obj = self.build_model_for_key(ks, temperature=temperature, model_override=preferred_model)
        try:
            _MODEL_KEY_MAP[model_obj] = ks
        except TypeError:
            pass
        return model_obj

    def record_usage(
        self,
        *,
        key_id: str,
        agent_name: str,
        prompt_tokens: Optional[int],
        completion_tokens: Optional[int],
        latency_ms: float,
        session_id: Optional[str] = None,
    ) -> None:
        pt = int(prompt_tokens or 0)
        ct = int(completion_tokens or 0)
        tot = pt + ct

        warning_msg: Optional[str] = None
        ks_ref: Optional[ManagedKeyState] = None

        with self._lock:
            ks = self._keys.get(key_id)
            if not ks:
                return
            ks_ref = ks
            ks.requests_count += 1
            ks.successful_requests += 1
            ks.last_used_at = datetime.now(timezone.utc)
            ks.total_latency_ms += latency_ms
            ks.health_status = "healthy"
            ks.prompt_tokens_used += pt
            ks.completion_tokens_used += ct
            ks.estimated_tokens_used += tot
            ks.daily_usage_estimate += tot
            cost = estimate_cost_usd(ks.model, pt, ct) if tot > 0 else 0.0
            ks.estimated_cost_usd += cost

            self._total_prompt_tokens += pt
            self._total_completion_tokens += ct
            self._total_cost_usd += cost

            qg = self._quota_groups.get(ks.quota_group)
            if qg:
                qg.estimated_tokens_used += tot

            # Per-agent, per-provider, per-session counters
            ag = self._usage_by_agent.setdefault(agent_name, {"requests": 0, "tokens": 0, "failures": 0})
            ag["requests"] += 1
            ag["tokens"] += tot

            pv = self._usage_by_provider.setdefault(ks.provider, {"requests": 0, "tokens": 0, "cost_usd": 0.0})
            pv["requests"] += 1
            pv["tokens"] += tot
            pv["cost_usd"] = round(pv["cost_usd"] + cost, 6)

            if session_id:
                ss = self._usage_by_session.setdefault(session_id, {"requests": 0, "tokens": 0})
                ss["requests"] += 1
                ss["tokens"] += tot

            util_pct = ks.utilization_pct
            if util_pct is not None:
                if util_pct >= 100.0:
                    ks.health_status = "exhausted"
                    warning_msg = f"Key '{ks.key_id}' reached 100% of configured token budget ({util_pct:.1f}%)."
                elif util_pct >= self.critical_pct and ks.warning_emitted_pct < self.critical_pct:
                    ks.warning_emitted_pct = self.critical_pct
                    ks.health_status = "degraded"
                    warning_msg = f"Key '{ks.key_id}' crossed critical budget threshold ({util_pct:.1f}% >= {self.critical_pct}%)."
                elif util_pct >= self.warning_pct and ks.warning_emitted_pct < self.warning_pct:
                    ks.warning_emitted_pct = self.warning_pct
                    warning_msg = f"Key '{ks.key_id}' crossed warning budget threshold ({util_pct:.1f}% >= {self.warning_pct}%)."

        self._emit_routing_event(
            event_type=AgentActivityEventType.API_USAGE_RECORDED,
            agent_name=agent_name,
            key_state=ks_ref,
            action_name="Recorded LLM token usage",
            safe_output_summary=f"prompt={pt} completion={ct} total={tot} latency={latency_ms:.1f}ms",
            duration_ms=latency_ms,
        )
        if warning_msg and ks_ref:
            self._emit_routing_event(
                event_type=AgentActivityEventType.API_BUDGET_WARNING,
                agent_name=agent_name,
                key_state=ks_ref,
                status="completed",
                action_name="Token budget threshold reached",
                decision_summary=warning_msg,
            )

    def record_failure(
        self,
        *,
        key_id: str,
        agent_name: str,
        exc: BaseException,
        latency_ms: float = 0.0,
    ) -> str:
        """Classify failure, update key/quota-group cooldowns, and return error category."""
        err_kind = classify_router_error(exc)
        safe_err = sanitize_secret_text(str(exc), list(self._secrets.values()))
        ks_ref: Optional[ManagedKeyState] = None

        with self._lock:
            ks = self._keys.get(key_id)
            if ks:
                ks_ref = ks
                ks.requests_count += 1
                ks.failed_requests += 1
                ks.last_used_at = datetime.now(timezone.utc)
                ks.last_error = f"{err_kind}: {safe_err}"
                ag = self._usage_by_agent.setdefault(agent_name, {"requests": 0, "tokens": 0, "failures": 0})
                ag["requests"] += 1
                ag["failures"] += 1

                if err_kind == "auth_error":
                    ks.health_status = "disabled"
                    ks.enabled = False
                elif err_kind == "rate_limit":
                    ks.rate_limit_count += 1
                    ks.health_status = "cooldown"
                    cd = time.monotonic() + self.cooldown_seconds
                    ks.cooldown_until = cd
                    qg = self._quota_groups.get(ks.quota_group)
                    if qg:
                        qg.cooldown_until = cd
                        qg.last_error = safe_err
                elif err_kind == "transient":
                    ks.health_status = "degraded"

        if err_kind == "rate_limit" and ks_ref:
            self._emit_routing_event(
                event_type=AgentActivityEventType.API_RATE_LIMITED,
                agent_name=agent_name,
                key_state=ks_ref,
                status="failed",
                action_name="Provider rate limit / quota hit",
                error_code="RATE_LIMIT",
                decision_summary=f"Quota group '{ks_ref.quota_group}' placed in {self.cooldown_seconds}s cooldown.",
                duration_ms=latency_ms,
            )
            self._emit_routing_event(
                event_type=AgentActivityEventType.API_KEY_COOLDOWN,
                agent_name=agent_name,
                key_state=ks_ref,
                status="completed",
                action_name="Cooldown activated",
                decision_summary=f"Key '{ks_ref.key_id}' and quota group '{ks_ref.quota_group}' cooling down.",
            )
        else:
            self._emit_routing_event(
                event_type=AgentActivityEventType.API_REQUEST_FAILED,
                agent_name=agent_name,
                key_state=ks_ref,
                status="failed",
                action_name=f"Request failed ({err_kind})",
                error_code=err_kind.upper(),
                safe_output_summary=safe_err,
                duration_ms=latency_ms,
            )
        return err_kind

    def execute_with_failover(
        self,
        *,
        agent_name: str,
        call_fn: Callable[[BaseChatModel, ManagedKeyState], Tuple[Any, Dict[str, Any]]],
        temperature: float = 0.2,
        preferred_model: Optional[str] = None,
        requires_structured_output: bool = False,
        requires_tool_calling: bool = False,
    ) -> Tuple[Any, Dict[str, Any]]:
        """Execute an LLM operation with intelligent key selection, quota-group failover, and bounded retries."""
        excluded_keys: set[str] = set()
        excluded_groups: set[str] = set()
        last_exc: Optional[BaseException] = None
        previous_provider: Optional[str] = None
        ctx = get_active_trace_context() or {}
        session_id = ctx.get("session_id")

        for attempt in range(1, self.max_retries + 1):
            ks = self.select_key(
                agent_name=agent_name,
                preferred_model=preferred_model,
                requires_structured_output=requires_structured_output,
                requires_tool_calling=requires_tool_calling,
                excluded_key_ids=excluded_keys,
                excluded_quota_groups=excluded_groups,
            )

            if attempt > 1:
                with self._lock:
                    self._failover_count += 1
                self._emit_routing_event(
                    event_type=AgentActivityEventType.API_FAILOVER_STARTED,
                    agent_name=agent_name,
                    key_state=ks,
                    action_name=f"Failover attempt {attempt}/{self.max_retries}",
                    decision_summary=f"Switched to key '{ks.key_id}' ({ks.provider}/{ks.model}).",
                )
                if previous_provider and previous_provider != ks.provider:
                    self._emit_routing_event(
                        event_type=AgentActivityEventType.API_PROVIDER_SWITCHED,
                        agent_name=agent_name,
                        key_state=ks,
                        action_name=f"Switched provider {previous_provider} -> {ks.provider}",
                        decision_summary=f"Independent provider fallback from {previous_provider} to {ks.provider}.",
                    )

            previous_provider = ks.provider
            self._emit_routing_event(
                event_type=AgentActivityEventType.API_REQUEST_STARTED,
                agent_name=agent_name,
                key_state=ks,
                status="running",
                action_name=f"Start LLM call (attempt {attempt})",
            )

            t0 = time.perf_counter()
            try:
                model = self.build_model_for_key(ks, temperature=temperature, model_override=preferred_model)
                result, meta = call_fn(model, ks)
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                self.record_usage(
                    key_id=ks.key_id,
                    agent_name=agent_name,
                    prompt_tokens=meta.get("prompt_tokens"),
                    completion_tokens=meta.get("completion_tokens"),
                    latency_ms=elapsed_ms,
                    session_id=session_id,
                )
                if attempt > 1:
                    self._emit_routing_event(
                        event_type=AgentActivityEventType.API_REQUEST_RECOVERED,
                        agent_name=agent_name,
                        key_state=ks,
                        action_name="Recovered after failover",
                        decision_summary=f"Succeeded on attempt {attempt} via '{ks.key_id}'.",
                        duration_ms=elapsed_ms,
                    )
                meta["key_id"] = ks.key_id
                meta["provider"] = ks.provider
                meta["model"] = ks.model
                return result, meta
            except Exception as exc:
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                last_exc = exc
                err_kind = self.record_failure(
                    key_id=ks.key_id,
                    agent_name=agent_name,
                    exc=exc,
                    latency_ms=elapsed_ms,
                )
                if err_kind == "invalid_request":
                    raise
                if err_kind == "rate_limit":
                    # Never bypass shared quota by rotating within the same quota group
                    excluded_groups.add(ks.quota_group)
                excluded_keys.add(ks.key_id)

                if attempt < self.max_retries:
                    delay = min(4.0, (0.25 * (2 ** (attempt - 1))) + random.uniform(0.0, 0.15))
                    time.sleep(delay)

        assert last_exc is not None
        raise last_exc

    def update_key_settings(
        self,
        key_id: str,
        *,
        enabled: Optional[bool] = None,
        token_budget: Optional[int] = None,
    ) -> ManagedKeyState:
        with self._lock:
            ks = self._keys.get(key_id)
            if not ks:
                raise KeyError(f"Key '{key_id}' not found.")
            if enabled is not None:
                ks.enabled = enabled
                ks.health_status = "healthy" if enabled else "disabled"
                if enabled:
                    ks.cooldown_until = 0.0
            if token_budget is not None:
                ks.configured_token_budget = token_budget if token_budget > 0 else None
                ks.quota_source = "local_budget" if ks.configured_token_budget else "unknown"
            return ks

    def update_router_config(
        self,
        *,
        warning_pct: Optional[float] = None,
        critical_pct: Optional[float] = None,
        stop_pct: Optional[float] = None,
        max_retries: Optional[int] = None,
        provider_priority: Optional[List[str]] = None,
        model_fallback_order: Optional[List[str]] = None,
    ) -> None:
        with self._lock:
            if warning_pct is not None:
                self.warning_pct = float(warning_pct)
            if critical_pct is not None:
                self.critical_pct = float(critical_pct)
            if stop_pct is not None:
                self.stop_pct = float(stop_pct)
            if max_retries is not None:
                self.max_retries = max(1, min(10, int(max_retries)))
            if provider_priority:
                self.provider_priority = [p.strip().lower() for p in provider_priority if p.strip()]
            if model_fallback_order:
                self.model_fallback_order = [m.strip() for m in model_fallback_order if m.strip()]

    def get_dashboard_snapshot(self) -> Dict[str, Any]:
        """Return safe, secret-free router health, provider overview, usage analytics, and timeline."""
        with self._lock:
            keys_list = [ks.to_safe_dict() for ks in self._keys.values()]
            providers: Dict[str, Dict[str, Any]] = {}
            for ks in self._keys.values():
                p = providers.setdefault(
                    ks.provider,
                    {
                        "provider": ks.provider,
                        "active_models": set(),
                        "healthy_keys": 0,
                        "total_keys": 0,
                        "available": False,
                        "configured_budget": 0,
                        "has_budget": False,
                        "tokens_used": 0,
                        "requests_count": 0,
                    },
                )
                p["active_models"].add(ks.model)
                p["total_keys"] += 1
                if ks.enabled and ks.health_status not in ("disabled", "exhausted") and ks.cooldown_until <= time.monotonic():
                    p["healthy_keys"] += 1
                    p["available"] = True
                if ks.configured_token_budget:
                    p["configured_budget"] += ks.configured_token_budget
                    p["has_budget"] = True
                p["tokens_used"] += ks.estimated_tokens_used
                p["requests_count"] += ks.requests_count

            provider_overview = []
            for p in providers.values():
                provider_overview.append(
                    {
                        "provider": p["provider"],
                        "active_models": sorted(p["active_models"]),
                        "health": "healthy" if p["available"] else "unavailable",
                        "available": p["available"],
                        "healthy_keys": p["healthy_keys"],
                        "total_keys": p["total_keys"],
                        "configured_budget": p["configured_budget"] if p["has_budget"] else None,
                        "tokens_used": p["tokens_used"],
                        "requests_count": p["requests_count"],
                    }
                )

            total_failed = sum(ks.failed_requests for ks in self._keys.values())
            return {
                "providers": provider_overview,
                "keys": keys_list,
                "quota_groups": [
                    {
                        "quota_group": qg.quota_group,
                        "provider": qg.provider,
                        "exhausted": qg.exhausted,
                        "cooldown_active": qg.cooldown_until > time.monotonic(),
                        "estimated_tokens_used": qg.estimated_tokens_used,
                        "configured_token_budget": qg.configured_token_budget,
                    }
                    for qg in self._quota_groups.values()
                ],
                "usage_analytics": {
                    "total_prompt_tokens": self._total_prompt_tokens,
                    "total_completion_tokens": self._total_completion_tokens,
                    "total_tokens": self._total_prompt_tokens + self._total_completion_tokens,
                    "estimated_cost_usd": round(self._total_cost_usd, 6),
                    "failed_requests": total_failed,
                    "failover_count": self._failover_count,
                    "usage_by_agent": dict(self._usage_by_agent),
                    "usage_by_provider": dict(self._usage_by_provider),
                    "usage_by_session": dict(self._usage_by_session),
                },
                "routing_activity": list(reversed(self._routing_events[-50:])),
                "config": {
                    "warning_pct": self.warning_pct,
                    "critical_pct": self.critical_pct,
                    "stop_pct": self.stop_pct,
                    "max_retries": self.max_retries,
                    "cooldown_seconds": self.cooldown_seconds,
                    "provider_priority": list(self.provider_priority),
                    "model_fallback_order": list(self.model_fallback_order),
                },
            }


_MODEL_KEY_MAP: "weakref.WeakKeyDictionary[Any, ManagedKeyState]" = weakref.WeakKeyDictionary()
_router_instance: Optional[LLMKeyRouter] = None
_router_lock = threading.Lock()


def get_key_for_model(model_obj: Any) -> Optional[ManagedKeyState]:
    """Return the ManagedKeyState associated with a router-built LangChain model, if any."""
    try:
        return _MODEL_KEY_MAP.get(model_obj)
    except TypeError:
        return None


def get_llm_router() -> LLMKeyRouter:
    """Return the singleton LLMKeyRouter instance."""
    global _router_instance
    if _router_instance is None:
        with _router_lock:
            if _router_instance is None:
                _router_instance = LLMKeyRouter()
    return _router_instance
