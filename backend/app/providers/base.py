"""Provider contracts shared by every adapter."""
from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

import httpx

from app.core.logging import log

logger = logging.getLogger("b2c.providers")
T = TypeVar("T")


class ProviderError(Exception):
    provider = "unknown"

    @property
    def provider_name(self) -> str:
        """The provider that failed: set explicitly by HTTP errors, otherwise read from the message prefix."""
        if self.provider != "unknown":
            return self.provider
        msg = str(self).lower()
        for prefix, name in (("claude", "anthropic"), ("replicate", "replicate"), ("elevenlabs", "elevenlabs")):
            if msg.startswith(prefix):
                return name
        return "unknown"


class TransientProviderError(ProviderError):
    """Retryable: timeouts, rate limits, 5xx, provider queue hiccups."""


class PermanentProviderError(ProviderError):
    """Not retryable: bad input, auth failure, content policy refusal, unsupported model."""


class ProviderNotConfigured(PermanentProviderError):
    pass


@dataclass
class Usage:
    provider: str
    operation: str
    model: str | None
    units: float
    unit_type: str
    cost_cents: int
    latency_ms: int = 0
    is_simulated: bool = False


@dataclass
class MediaResult:
    path: Path
    mime_type: str
    usage: Usage
    duration_sec: float | None = None
    is_simulated: bool = False
    provider: str = ""
    model: str | None = None
    metadata: dict = field(default_factory=dict)


class Provider(ABC):
    name: str = "provider"
    is_simulated: bool = False

    @abstractmethod
    def describe(self) -> dict: ...


def classify_http_error(provider: str, resp: httpx.Response) -> ProviderError:
    code = resp.status_code
    body = resp.text[:300]
    if code in (408, 409, 425, 429) or code >= 500:
        err: ProviderError = TransientProviderError(f"{provider} HTTP {code}: {body}")
    else:
        err = PermanentProviderError(f"{provider} HTTP {code}: {body}")
    err.provider = provider
    return err


def call_with_retries(fn: Callable[[], T], *, provider: str, attempts: int = 3, base_delay: float = 2.0) -> T:
    """Short in-call retries for transient failures; job-level retries handle longer outages."""
    last: Exception | None = None
    for i in range(attempts):
        try:
            return fn()
        except (httpx.TimeoutException, httpx.TransportError) as e:
            last = TransientProviderError(f"{provider} network error: {e.__class__.__name__}")
        except TransientProviderError as e:
            last = e
        if i < attempts - 1:
            delay = base_delay * (2 ** i)
            log(logger, logging.WARNING, "provider transient failure, retrying", provider=provider,
                attempt=i + 1, delay=delay, error=str(last)[:200])
            time.sleep(delay)
    assert last is not None
    raise last


def require(value: str | None, what: str) -> str:
    if not value or not str(value).strip():
        raise PermanentProviderError(f"missing required input: {what}")
    return str(value)
