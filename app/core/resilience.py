import concurrent.futures
import hashlib
import random
import threading
import time
from enum import Enum
from typing import Any, Callable, Dict, Optional, Tuple, Type, TypeVar

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

T = TypeVar("T")


class CircuitState(str, Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a call is blocked because the circuit breaker is OPEN."""


class CircuitBreaker:
    """Thread-safe Circuit Breaker for external service calls (ERPNext, MCP, LLM)."""

    def __init__(
        self,
        name: str,
        failure_threshold: Optional[int] = None,
        recovery_timeout: Optional[float] = None,
    ):
        self.name = name
        self.failure_threshold = failure_threshold or settings.CIRCUIT_BREAKER_FAILURE_THRESHOLD
        self.recovery_timeout = recovery_timeout or settings.CIRCUIT_BREAKER_RECOVERY_SECONDS
        self._state = CircuitState.CLOSED
        self._failure_count = 0
        self._opened_at: Optional[float] = None
        self._half_open_in_flight = False
        self._lock = threading.Lock()

    @property
    def state(self) -> CircuitState:
        with self._lock:
            if self._state == CircuitState.OPEN and self._opened_at is not None:
                if (time.monotonic() - self._opened_at) >= self.recovery_timeout:
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_in_flight = False
                    logger.info(f"CircuitBreaker[{self.name}] transitioned to HALF_OPEN")
            return self._state

    def record_success(self) -> None:
        with self._lock:
            if self._state != CircuitState.CLOSED:
                logger.info(f"CircuitBreaker[{self.name}] recovered -> CLOSED")
            self._state = CircuitState.CLOSED
            self._failure_count = 0
            self._opened_at = None
            self._half_open_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            self._failure_count += 1
            self._half_open_in_flight = False
            if self._state == CircuitState.HALF_OPEN or self._failure_count >= self.failure_threshold:
                self._state = CircuitState.OPEN
                self._opened_at = time.monotonic()
                logger.warning(
                    f"CircuitBreaker[{self.name}] OPENED after {self._failure_count} failures"
                )

    def call(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        with self._lock:
            if self._state == CircuitState.OPEN and self._opened_at is not None:
                if (time.monotonic() - self._opened_at) >= self.recovery_timeout:
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_in_flight = False
                    logger.info(f"CircuitBreaker[{self.name}] transitioned to HALF_OPEN")

            if self._state == CircuitState.OPEN:
                raise CircuitBreakerOpenError(f"CircuitBreaker[{self.name}] is OPEN; fast-failing call.")

            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_in_flight:
                    raise CircuitBreakerOpenError(
                        f"CircuitBreaker[{self.name}] is HALF_OPEN with a trial request already in flight."
                    )
                self._half_open_in_flight = True

        try:
            result = fn(*args, **kwargs)
            self.record_success()
            return result
        except Exception:
            self.record_failure()
            raise


class RetryPolicy:
    """Exponential backoff with jitter retry executor."""

    def __init__(
        self,
        max_attempts: Optional[int] = None,
        base_delay: Optional[float] = None,
        max_delay: float = 16.0,
        retryable_exceptions: Tuple[Type[BaseException], ...] = (Exception,),
        should_retry: Optional[Callable[[BaseException], bool]] = None,
    ):
        self.max_attempts = max(1, max_attempts or settings.RETRY_MAX_ATTEMPTS)
        self.base_delay = base_delay if base_delay is not None else settings.RETRY_BASE_DELAY_SECONDS
        self.max_delay = max_delay
        self.retryable_exceptions = retryable_exceptions
        self.should_retry = should_retry

    def execute(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        last_exc: Optional[BaseException] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return fn(*args, **kwargs)
            except CircuitBreakerOpenError:
                raise
            except self.retryable_exceptions as exc:
                if self.should_retry is not None and not self.should_retry(exc):
                    raise
                last_exc = exc
                if attempt == self.max_attempts:
                    break
                delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
                jitter = random.uniform(0, delay * 0.25)
                sleep_for = delay + jitter
                logger.warning(
                    f"Retry attempt {attempt}/{self.max_attempts} failed ({exc}); "
                    f"backing off {sleep_for:.2f}s"
                )
                time.sleep(sleep_for)
        assert last_exc is not None
        raise last_exc


class IdempotencyStore:
    """In-memory idempotency cache with deterministic key derivation."""

    def __init__(self, ttl_seconds: float = 3600.0):
        self.ttl_seconds = ttl_seconds
        self._store: Dict[str, Tuple[float, Any]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def derive_key(*parts: Any) -> str:
        raw = "|".join(str(p) for p in parts)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def get(self, key: str) -> Optional[Any]:
        with self._lock:
            entry = self._store.get(key)
            if not entry:
                return None
            ts, value = entry
            if (time.monotonic() - ts) > self.ttl_seconds:
                del self._store[key]
                return None
            return value

    def set(self, key: str, value: Any) -> None:
        with self._lock:
            self._store[key] = (time.monotonic(), value)


class QuotaExhaustedError(RuntimeError):
    """Raised immediately when Gemini API quota/rate-limit is exhausted (never retried)."""


def is_quota_error(exc: BaseException) -> bool:
    """Detect quota / 429 / ResourceExhausted errors that must not be retried."""
    cls_name = type(exc).__name__.lower()
    msg = str(exc).lower()
    markers = ("quota", "resourceexhausted", "resource_exhausted", "429", "rate limit", "too many requests")
    return any(m in cls_name or m in msg for m in markers)


_llm_circuit_breaker = CircuitBreaker("gemini_llm")


def get_llm_circuit_breaker() -> CircuitBreaker:
    """Return the shared Gemini LLM circuit breaker instance."""
    return _llm_circuit_breaker


def extract_token_usage(response: Any) -> Dict[str, Any]:
    """Extract prompt/completion token counts when available; return None (never fabricate 0) if absent."""
    usage = getattr(response, "usage_metadata", None)
    if isinstance(usage, dict):
        pt = usage.get("input_tokens") if "input_tokens" in usage else usage.get("prompt_tokens")
        ct = usage.get("output_tokens") if "output_tokens" in usage else usage.get("completion_tokens")
        if pt is not None or ct is not None:
            return {
                "prompt_tokens": int(pt) if pt is not None else None,
                "completion_tokens": int(ct) if ct is not None else None,
                "tokens_available": True,
            }
    meta = getattr(response, "response_metadata", None)
    if isinstance(meta, dict):
        tu = meta.get("token_usage") or meta.get("usage_metadata") or {}
        if isinstance(tu, dict):
            pt = tu.get("prompt_tokens") if "prompt_tokens" in tu else tu.get("prompt_token_count")
            ct = tu.get("completion_tokens") if "completion_tokens" in tu else tu.get("candidates_token_count")
            if pt is not None or ct is not None:
                return {
                    "prompt_tokens": int(pt) if pt is not None else None,
                    "completion_tokens": int(ct) if ct is not None else None,
                    "tokens_available": True,
                }
    return {"prompt_tokens": None, "completion_tokens": None, "tokens_available": False}


def classify_error_category(exc: BaseException) -> str:
    """Categorize LLM invocation errors without exposing sensitive details."""
    if isinstance(exc, QuotaExhaustedError) or is_quota_error(exc):
        return "quota_exhausted"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, CircuitBreakerOpenError):
        return "circuit_open"
    if "validation" in type(exc).__name__.lower():
        return "validation_error"
    return "llm_error"


def get_routed_chat_model(
    agent_name: str,
    temperature: float = 0.2,
    preferred_model: Optional[str] = None,
    requires_structured_output: bool = False,
    requires_tool_calling: bool = False,
) -> Any:
    """Centralized LangChain model factory backed by LLMKeyRouter."""
    from app.services.llm_router import NoEligibleAPIKeyError, get_llm_router

    has_any_env_key = any(
        bool(getattr(settings, attr, "").strip())
        for attr in (
            "GEMINI_API_KEY",
            "GEMINI_API_KEYS",
            "GEMINI_API_KEYS_CONFIG_JSON",
            "OPENAI_API_KEY",
            "OPENAI_API_KEYS",
        )
    )
    if not has_any_env_key:
        raise NoEligibleAPIKeyError("GEMINI_API_KEY is not configured.")

    return get_llm_router().get_langchain_model(
        agent_name=agent_name,
        temperature=temperature,
        preferred_model=preferred_model,
        requires_structured_output=requires_structured_output,
        requires_tool_calling=requires_tool_calling,
    )


def resilient_llm_invoke(
    fn: Callable[..., T],
    *args: Any,
    agent_name: str = "llm",
    timeout_seconds: float = 30.0,
    retry_policy: Optional[RetryPolicy] = None,
    circuit_breaker: Optional[CircuitBreaker] = None,
    **kwargs: Any,
) -> Tuple[T, Dict[str, Any]]:
    """Execute an LLM call with timeout, bounded exponential backoff, circuit breaker, and fail-fast quota handling."""
    policy = retry_policy or RetryPolicy(
        max_attempts=settings.RETRY_MAX_ATTEMPTS,
        base_delay=settings.RETRY_BASE_DELAY_SECONDS,
        should_retry=lambda e: not is_quota_error(e),
    )
    breaker = circuit_breaker or _llm_circuit_breaker
    attempts = 0
    start = time.perf_counter()

    def _run_once() -> T:
        nonlocal attempts
        attempts += 1
        try:
            if timeout_seconds and timeout_seconds > 0:
                with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(fn, *args, **kwargs)
                    try:
                        return fut.result(timeout=timeout_seconds)
                    except concurrent.futures.TimeoutError as exc:
                        raise TimeoutError(f"LLM call for '{agent_name}' timed out after {timeout_seconds}s") from exc
            return fn(*args, **kwargs)
        except Exception as exc:
            if is_quota_error(exc):
                raise QuotaExhaustedError(f"Quota exhausted in '{agent_name}': {exc}") from exc
            raise

    orig_should_retry = policy.should_retry
    policy.should_retry = lambda e: (not isinstance(e, QuotaExhaustedError)) and (
        orig_should_retry(e) if orig_should_retry else True
    )

    try:
        result = breaker.call(policy.execute, _run_once)
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
        tokens = extract_token_usage(result)
        meta_out = {
            "agent": agent_name,
            "status": "success",
            "attempts": attempts,
            "latency_ms": elapsed_ms,
            **tokens,
        }
        _record_router_outcome(getattr(fn, "__self__", None), agent_name, meta_out, None)
        return result, meta_out
    except QuotaExhaustedError as exc:
        _record_router_outcome(getattr(fn, "__self__", None), agent_name, None, exc)
        raise
    except Exception as exc:
        _record_router_outcome(getattr(fn, "__self__", None), agent_name, None, exc)
        if is_quota_error(exc):
            raise QuotaExhaustedError(f"Quota exhausted in '{agent_name}': {exc}") from exc
        raise


def _record_router_outcome(
    model_obj: Any,
    agent_name: str,
    meta: Optional[Dict[str, Any]],
    exc: Optional[BaseException],
) -> None:
    """Record usage or failure back to LLMKeyRouter when model_obj was router-provisioned."""
    if model_obj is None:
        return
    try:
        from app.services.agent_activity_service import get_active_trace_context
        from app.services.llm_router import get_key_for_model, get_llm_router

        ks = get_key_for_model(model_obj)
        if ks is None:
            return
        router = get_llm_router()
        if exc is not None:
            router.record_failure(key_id=ks.key_id, agent_name=agent_name, exc=exc)
        elif meta is not None:
            ctx = get_active_trace_context() or {}
            router.record_usage(
                key_id=ks.key_id,
                agent_name=agent_name,
                prompt_tokens=meta.get("prompt_tokens"),
                completion_tokens=meta.get("completion_tokens"),
                latency_ms=float(meta.get("latency_ms", 0.0)),
                session_id=ctx.get("session_id"),
            )
    except Exception:
        pass


def invoke_structured_llm(
    llm: Any,
    schema: Type[T],
    messages: Any,
    agent_name: str,
    timeout_seconds: float = 30.0,
    retry_policy: Optional[RetryPolicy] = None,
    circuit_breaker: Optional[CircuitBreaker] = None,
) -> Tuple[T, Dict[str, Any]]:
    """Invoke structured output with include_raw=True when supported to preserve token metadata."""
    try:
        structured_llm = llm.with_structured_output(schema, include_raw=True)
    except TypeError:
        structured_llm = llm.with_structured_output(schema)

    raw_or_parsed, meta = resilient_llm_invoke(
        structured_llm.invoke,
        messages,
        agent_name=agent_name,
        timeout_seconds=timeout_seconds,
        retry_policy=retry_policy,
        circuit_breaker=circuit_breaker,
    )

    if isinstance(raw_or_parsed, dict) and ("raw" in raw_or_parsed or "parsed" in raw_or_parsed):
        parsing_err = raw_or_parsed.get("parsing_error")
        parsed = raw_or_parsed.get("parsed")
        raw_msg = raw_or_parsed.get("raw")
        if raw_msg is not None:
            tokens = extract_token_usage(raw_msg)
            meta["prompt_tokens"] = tokens["prompt_tokens"]
            meta["completion_tokens"] = tokens["completion_tokens"]
            meta["tokens_available"] = tokens["tokens_available"]
            if tokens.get("tokens_available"):
                _record_router_outcome(llm, agent_name, meta, None)
        if parsed is None:
            raise ValueError(f"Structured output parsing failed in '{agent_name}': {parsing_err}")
    else:
        parsed = raw_or_parsed

    if isinstance(parsed, dict):
        parsed = schema.model_validate(parsed)
    elif not isinstance(parsed, schema):
        raise ValueError(f"Unexpected structured output type in '{agent_name}': {type(parsed)}")

    return parsed, meta
