import json
import logging
from datetime import date
from types import SimpleNamespace

import groq
import httpx
import pytest

from agent.llm.client import (
    Completion,
    FakeLLMClient,
    GroqLLMClient,
    LLMError,
    LLMInvalidOutput,
    LLMQuotaExhausted,
    LLMRateLimited,
    LLMTimeout,
    TokenCounter,
)
from agent.llm.schemas import ClassifierOutput, strict_json_schema

VALID = {
    "intencao": "informacao", "area": "indefinida", "area_evidencia": None, "risco": False,
    "emocao_forte": False, "prazo": False, "data_pedida": None, "confianca": 0.9,
}
SECRET_TEXT = "texto-ficticio-do-cliente"
REQUEST = httpx.Request("POST", "https://api.groq.com")


def test_invalid_json_is_retried_once_with_the_error():
    llm = FakeLLMClient(["not json", VALID])
    assert llm.classify("oi").intencao == "informacao"
    assert len(llm.calls) == 2
    assert "inválida" in llm.calls[1][-1]["content"]


def test_invalid_json_twice_gives_up():
    llm = FakeLLMClient(["not json", {**VALID, "confianca": 2.0}])
    with pytest.raises(LLMInvalidOutput):
        llm.classify("oi")
    assert len(llm.calls) == 2


def test_truncated_reply_counts_as_invalid_json():
    llm = FakeLLMClient([Completion(json.dumps(VALID), finish_reason="length"), VALID])
    llm.classify("oi")
    assert len(llm.calls) == 2


def test_timeout_is_not_retried():
    llm = FakeLLMClient([LLMTimeout("t")])
    with pytest.raises(LLMTimeout):
        llm.classify("oi")
    assert len(llm.calls) == 1


def test_429_is_not_retried():
    llm = FakeLLMClient([LLMRateLimited("429")])
    with pytest.raises(LLMRateLimited):
        llm.classify("oi")
    assert len(llm.calls) == 1


def test_quota_exhausted_stops_calls_and_resets_next_day():
    day = [date(2026, 1, 1)]
    counter = TokenCounter(limit=1000, ratio=0.9, today=lambda: day[0])
    llm = FakeLLMClient([VALID], counter=counter)
    counter.add(900)
    with pytest.raises(LLMQuotaExhausted):
        llm.classify("oi")
    assert llm.calls == []
    day[0] = date(2026, 1, 2)
    llm.classify("oi")
    assert counter.used == 100


def test_client_text_is_never_logged(caplog):
    caplog.set_level(logging.DEBUG)
    llm = FakeLLMClient([SECRET_TEXT, json.dumps({**VALID, "intencao": SECRET_TEXT})])
    with pytest.raises(LLMInvalidOutput):
        llm.classify(SECRET_TEXT)
    assert caplog.records
    assert SECRET_TEXT not in caplog.text


def test_sdk_logger_never_reaches_debug():
    assert logging.getLogger("groq._base_client").getEffectiveLevel() >= logging.WARNING


def test_integer_confidence_is_accepted():
    assert FakeLLMClient([{**VALID, "confianca": 1}]).classify("oi").confianca == 1.0


def test_schema_fits_strict_mode():
    schema = strict_json_schema(ClassifierOutput)
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == set(VALID)
    assert schema["properties"]["data_pedida"]["type"] == ["string", "null"]
    assert "minimum" not in schema["properties"]["confianca"]


class StubSDK:
    """Stands in for groq.Groq; records the request and returns or raises."""

    def __init__(self, outcome):
        self.outcome, self.request = outcome, None
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.request = kwargs
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def _status_error(cls, status, message):
    return cls(message, response=httpx.Response(status, request=REQUEST), body=None)


def test_groq_request_parameters():
    choice = SimpleNamespace(
        message=SimpleNamespace(content=json.dumps(VALID)), finish_reason="stop"
    )
    usage = SimpleNamespace(total_tokens=30, prompt_tokens=20, completion_tokens=10)
    sdk = StubSDK(SimpleNamespace(choices=[choice], usage=usage))
    llm = GroqLLMClient(sdk=sdk)
    llm.classify("oi")
    assert sdk.request["model"] == "openai/gpt-oss-120b"
    assert sdk.request["reasoning_effort"] == "low"
    assert sdk.request["include_reasoning"] is False
    assert sdk.request["response_format"]["json_schema"]["strict"] is True
    assert [m["role"] for m in sdk.request["messages"]] == ["system", "user"]
    assert llm.counter.used == 30


@pytest.mark.parametrize(
    "error, expected",
    [
        (groq.APITimeoutError(request=REQUEST), LLMTimeout),
        (_status_error(groq.RateLimitError, 429, "rate limit"), LLMRateLimited),
        (_status_error(groq.BadRequestError, 400, "invalid JSON schema"), LLMInvalidOutput),
        (_status_error(groq.AuthenticationError, 401, "bad key"), LLMError),
    ],
)
def test_groq_errors_are_translated(error, expected):
    with pytest.raises(expected):
        GroqLLMClient(sdk=StubSDK(error)).complete([], ClassifierOutput)


def test_groq_sdk_does_not_retry_and_uses_the_20s_timeout():
    sdk = GroqLLMClient(api_key="fake-key-for-test")._sdk
    assert sdk.max_retries == 0
    assert sdk.timeout == 20.0


def test_missing_key_is_a_model_failure():
    with pytest.raises(LLMError):
        GroqLLMClient().classify("oi")
