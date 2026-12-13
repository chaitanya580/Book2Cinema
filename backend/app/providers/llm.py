"""Claude adapter for structured story intelligence.

Uses structured outputs (``output_config.format`` with a JSON schema derived from the Pydantic
model) and validates the response with Pydantic. On a validation failure it retries once with the
validation error fed back. Streaming is used because analysis/screenplay prompts can be long.
"""
from __future__ import annotations

import logging
import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.logging import log
from app.providers.base import (PermanentProviderError, Provider, TransientProviderError, Usage)
from app.services.costs import llm_cost_cents

logger = logging.getLogger("b2c.llm")
M = TypeVar("M", bound=BaseModel)


class LLMProvider(Provider):
    is_ai = True

    def generate(self, *, system: str, prompt: str, schema: type[M], operation: str,
                 max_tokens: int = 32000) -> tuple[M, Usage]:
        raise NotImplementedError


class AnthropicLLM(LLMProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, effort: str, timeout: float) -> None:
        import anthropic

        self._anthropic = anthropic
        self.model = model
        self.effort = effort
        self.client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)

    def describe(self) -> dict:
        return {"provider": "Claude (Anthropic)", "model": self.model, "simulated": False}

    def generate(self, *, system: str, prompt: str, schema: type[M], operation: str,
                 max_tokens: int = 32000) -> tuple[M, Usage]:
        a = self._anthropic
        json_schema = a.transform_schema(schema)
        messages: list[dict] = [{"role": "user", "content": prompt}]
        in_tok = out_tok = 0
        started = time.monotonic()
        for attempt in range(2):
            try:
                with self.client.beta.messages.stream(
                    model=self.model,
                    max_tokens=max_tokens,
                    system=system,
                    messages=messages,
                    thinking={"type": "adaptive"},
                    output_config={"effort": self.effort,
                                   "format": {"type": "json_schema", "schema": json_schema}},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                ) as stream:
                    msg = stream.get_final_message()
            except a.RateLimitError as e:
                raise TransientProviderError(f"Claude rate limited: {e}") from e
            except a.InternalServerError as e:
                raise TransientProviderError(f"Claude server error: {e}") from e
            except (a.APITimeoutError, a.APIConnectionError) as e:
                raise TransientProviderError(f"Claude connection problem: {e.__class__.__name__}") from e
            except (a.AuthenticationError, a.PermissionDeniedError) as e:
                raise PermanentProviderError("Claude rejected the API key") from e
            except a.BadRequestError as e:
                raise PermanentProviderError(f"Claude rejected the request: {e}") from e
            except a.APIStatusError as e:
                if e.status_code >= 500 or e.status_code == 529:
                    raise TransientProviderError(f"Claude unavailable ({e.status_code})") from e
                raise PermanentProviderError(f"Claude error ({e.status_code})") from e

            in_tok += msg.usage.input_tokens or 0
            out_tok += msg.usage.output_tokens or 0
            if msg.stop_reason == "refusal":
                raise PermanentProviderError("Claude declined to process this content.")
            if msg.stop_reason == "max_tokens":
                raise PermanentProviderError(f"{operation}: response exceeded max_tokens; the input is too large "
                                             "for one step")
            text = next((b.text for b in msg.content if getattr(b, "type", "") == "text"), "")
            try:
                parsed = schema.model_validate_json(text)
                break
            except ValidationError as ve:
                log(logger, logging.WARNING, "llm output failed validation", operation=operation,
                    attempt=attempt + 1, errors=len(ve.errors()))
                if attempt == 1:
                    raise PermanentProviderError(f"{operation}: model output failed validation") from ve
                messages = messages + [
                    {"role": "assistant", "content": msg.content},  # returned unchanged (thinking blocks included)
                    {"role": "user", "content": f"That JSON failed validation:\n{ve}\nReturn corrected JSON only."},
                ]
        usage = Usage(self.name, operation, self.model, in_tok + out_tok, "tokens",
                      llm_cost_cents(in_tok, out_tok), int((time.monotonic() - started) * 1000))
        log(logger, logging.INFO, "llm call ok", operation=operation, input_tokens=in_tok, output_tokens=out_tok)
        return parsed, usage


    def check(self) -> dict:
        """Verifies the key and model without generating anything (a model lookup)."""
        a = self._anthropic
        try:
            m = self.client.models.retrieve(self.model)
        except (a.AuthenticationError, a.PermissionDeniedError):
            return {"ok": False, "detail": "The API key was rejected."}
        except a.NotFoundError:
            return {"ok": False, "detail": f"Model {self.model} is not available to this key."}
        except a.APIError as e:
            return {"ok": False, "detail": f"Anthropic API error: {e.__class__.__name__}"}
        return {"ok": True, "detail": f"Key accepted; model {getattr(m, 'id', self.model)} available."}


def get_llm() -> LLMProvider | None:
    s = get_settings()
    if s.anthropic_api_key:
        return AnthropicLLM(s.anthropic_api_key, s.anthropic_model, s.anthropic_effort, s.provider_timeout_seconds)
    return None
