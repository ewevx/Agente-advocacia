"""LLM client: failure policy and daily token counter, with Groq and fake backends.

Policy (ARQUITETURA.md, section b): 20 s timeout, one retry on invalid JSON, no
retry on 429, and no calls once 90% of the daily token limit is used. Neither the
API key nor the client text is ever logged.
"""

import json
import logging
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timezone

import groq
from pydantic import BaseModel, ValidationError

from agent.config import Settings
from agent.llm import prompts
from agent.llm.schemas import (
    Chunk,
    ClassifierOutput,
    ResponderOutput,
    strict_json_schema,
)

logger = logging.getLogger(__name__)
# The SDK logs request bodies, client text included, at DEBUG (also via GROQ_LOG).
logging.getLogger("groq").setLevel(logging.WARNING)


class LLMError(Exception):
    """Any failure to get a usable model output."""


class LLMTimeout(LLMError):
    pass


class LLMRateLimited(LLMError):
    pass


class LLMInvalidOutput(LLMError):
    pass


class LLMQuotaExhausted(LLMError):
    pass


@dataclass(frozen=True)
class Completion:
    content: str
    total_tokens: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int | None = None
    finish_reason: str = "stop"


def _utc_today() -> date:
    return datetime.now(timezone.utc).date()


class TokenCounter:
    """Tokens used today. In memory only: a restart starts again from zero."""

    def __init__(self, limit: int, ratio: float, today: Callable[[], date] = _utc_today):
        self._threshold = limit * ratio
        self._today = today
        self._day = today()
        self._used = 0
        self._lock = threading.Lock()

    def _roll(self) -> None:
        if self._today() != self._day:
            self._day, self._used = self._today(), 0

    def add(self, tokens: int) -> None:
        with self._lock:
            self._roll()
            self._used += tokens

    @property
    def used(self) -> int:
        with self._lock:
            self._roll()
            return self._used

    @property
    def exhausted(self) -> bool:
        return self.used >= self._threshold


class LLMClient(ABC):
    def __init__(self, settings: Settings | None = None, counter: TokenCounter | None = None):
        self.settings = settings or Settings()
        self.counter = counter or TokenCounter(
            self.settings.tpd_limit, self.settings.degraded_ratio
        )

    @abstractmethod
    def _send(self, messages: list[dict], name: str, schema: dict) -> Completion:
        """One request, no retries. Must raise only LLMError subclasses."""

    def complete(self, messages: list[dict], output: type[BaseModel]) -> Completion:
        """One counted request."""
        if self.counter.exhausted:
            raise LLMQuotaExhausted("daily token budget reached")
        completion = self._send(messages, output.__name__, strict_json_schema(output))
        self.counter.add(completion.total_tokens)
        return completion

    def classify(self, text: str) -> ClassifierOutput:
        return self._ask(prompts.classifier_messages(text), ClassifierOutput)

    def respond(self, text: str, chunks: list[Chunk]) -> ResponderOutput:
        return self._ask(prompts.responder_messages(text, chunks), ResponderOutput)

    def _ask(self, messages: list[dict], output: type[BaseModel]):
        for attempt in (1, 2):
            try:
                completion = self.complete(messages, output)
                if completion.finish_reason == "length":
                    raise LLMInvalidOutput("reply cut off before the JSON ended")
                return output.model_validate_json(completion.content)
            except ValidationError as exc:
                # Field names and error types only: input values may hold client text.
                problem = "; ".join(
                    f"{'.'.join(map(str, e['loc'])) or 'json'}: {e['type']}"
                    for e in exc.errors(include_input=False)
                )
            except LLMInvalidOutput as exc:
                problem = str(exc)
            except LLMError as exc:
                logger.warning("model call failed: %s", type(exc).__name__)
                raise
            logger.warning("invalid model output (attempt %d)", attempt)
            messages = messages + [
                {
                    "role": "user",
                    "content": f"A resposta anterior era inválida ({problem}). "
                    "Responda somente com o JSON do schema.",
                }
            ]
        raise LLMInvalidOutput("invalid output after one retry")


class GroqLLMClient(LLMClient):
    def __init__(
        self,
        api_key: str | None = None,
        settings: Settings | None = None,
        counter: TokenCounter | None = None,
        sdk: object | None = None,
    ):
        super().__init__(settings, counter)
        if sdk is None and api_key:
            # The SDK retries 429s and timeouts by default; the policy forbids it.
            sdk = groq.Groq(api_key=api_key, timeout=self.settings.timeout_s, max_retries=0)
        self._sdk = sdk

    def _send(self, messages: list[dict], name: str, schema: dict) -> Completion:
        if self._sdk is None:
            raise LLMError("GROQ_API_KEY is not set")
        # `from None` keeps request details out of tracebacks.
        try:
            response = self._sdk.chat.completions.create(
                model=self.settings.model,
                messages=messages,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": name, "strict": True, "schema": schema},
                },
                reasoning_effort=self.settings.reasoning_effort,
                include_reasoning=False,
                max_completion_tokens=self.settings.max_completion_tokens,
            )
        except groq.APITimeoutError:
            raise LLMTimeout("request timed out") from None
        except groq.RateLimitError:
            raise LLMRateLimited("rate limited (429)") from None
        except groq.BadRequestError as exc:
            detail = str(exc.message).lower()
            if "json" in detail or "schema" in detail:
                raise LLMInvalidOutput("output rejected by the schema check") from None
            raise LLMError("bad request (400)") from None
        except groq.GroqError as exc:
            raise LLMError(f"provider error: {type(exc).__name__}") from None

        choice, usage = response.choices[0], response.usage
        details = getattr(usage, "completion_tokens_details", None)
        return Completion(
            content=choice.message.content or "",
            total_tokens=usage.total_tokens,
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            reasoning_tokens=getattr(details, "reasoning_tokens", None),
            finish_reason=choice.finish_reason,
        )


class FakeLLMClient(LLMClient):
    """Replays a script of dicts, raw strings, Completions or exceptions."""

    def __init__(
        self,
        script=(),
        settings: Settings | None = None,
        counter: TokenCounter | None = None,
    ):
        super().__init__(settings, counter)
        self.script = list(script)
        self.calls: list[list[dict]] = []

    def _send(self, messages: list[dict], name: str, schema: dict) -> Completion:
        self.calls.append(messages)
        if not self.script:
            raise AssertionError("unexpected model call: the script is empty")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, Completion):
            return item
        content = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return Completion(content=content, total_tokens=100)
