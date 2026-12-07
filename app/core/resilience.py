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
