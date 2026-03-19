import structlog
import pybreaker
from aiolimiter import AsyncLimiter

log = structlog.get_logger(__name__)


class CollectorGuard:
    """Rate limiter + circuit breaker pair for a single API source."""

    def __init__(
        self,
        source_name: str,
        rate_limit: float = 1.0,
        fail_max: int = 5,
        reset_timeout: int = 60,
    ):
        self.source_name = source_name
        # AsyncLimiter requires acquire(n) where n <= max_rate.
        # For sub-1 rates (e.g. 0.5 req/s = 1 req/2s) flip to max_rate=1
        # with time_period = 1/rate_limit so the bucket always fits 1 token.
        if rate_limit < 1.0:
            self.limiter = AsyncLimiter(max_rate=1, time_period=1.0 / rate_limit)
        else:
            self.limiter = AsyncLimiter(max_rate=rate_limit, time_period=1.0)
        self.breaker = pybreaker.CircuitBreaker(
            fail_max=fail_max,
            reset_timeout=reset_timeout,
        )

    @property
    def is_open(self) -> bool:
        """True if the circuit breaker is open (source is failing)."""
        return self.breaker.current_state == "open"

    async def acquire(self) -> None:
        """Wait for a rate-limit token. Raises CircuitBreakerError if open."""
        if self.is_open:
            raise pybreaker.CircuitBreakerError(
                self.breaker, f"Circuit breaker open for {self.source_name}"
            )
        await self.limiter.acquire()

    def record_success(self) -> None:
        """Notify the circuit breaker of a successful call."""
        try:
            self.breaker.call(lambda: None)
        except Exception:
            pass

    def record_failure(self) -> None:
        """Notify the circuit breaker of a failed call."""

        def _raise() -> None:
            raise RuntimeError("collector_failure")

        try:
            self.breaker.call(_raise)
        except Exception:
            pass
