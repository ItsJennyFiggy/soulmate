from __future__ import annotations

import json

import httpx
import pytest
import respx

from app.decisions.providers.chat import OpenAICompatProvider
from app.decisions.schemas import Choice, DecisionRequest
from app.settings import Settings

CHAT_ENV = [
    "SOULMATE_CHAT_API_KEY", "SOULMATE_CHAT_BASE_URL", "SOULMATE_CHAT_MODEL",
    "SOULMATE_CHAT_MODEL_STRONG", "SOULMATE_CHAT_INPUT_PRICE_PER_MTOK",
    "SOULMATE_CHAT_OUTPUT_PRICE_PER_MTOK", "SOULMATE_MISTRAL_API_KEY",
    "SOULMATE_MISTRAL_BASE_URL", "SOULMATE_MISTRAL_MODEL", "SOULMATE_MISTRAL_MODEL_STRONG",
    "SOULMATE_MISTRAL_INPUT_PRICE_PER_MTOK", "SOULMATE_MISTRAL_OUTPUT_PRICE_PER_MTOK",
]


@pytest.fixture
def clean_chat_env(monkeypatch):
    for name in CHAT_ENV:
        monkeypatch.delenv(name, raising=False)


def test_chat_defaults_are_the_mistral_setup(clean_chat_env, tmp_path):
    s = Settings(data_dir=tmp_path, _env_file=None)
    assert s.chat_base_url == "https://api.mistral.ai/v1"
    assert s.chat_model == "deepseek-v4-1-flash-1017"
    assert s.chat_input_price_per_mtok == pytest.approx(0.30)
    assert s.chat_output_price_per_mtok == pytest.approx(1.20)
    assert s.chat_api_key is None


def test_legacy_mistral_env_maps_onto_chat(clean_chat_env, monkeypatch, tmp_path):
    monkeypatch.setenv("SOULMATE_MISTRAL_API_KEY", "legacy-key")
    monkeypatch.setenv("SOULMATE_MISTRAL_BASE_URL", "https://legacy.test/v1")
    monkeypatch.setenv("SOULMATE_MISTRAL_MODEL", "legacy-model")
    monkeypatch.setenv("SOULMATE_MISTRAL_MODEL_STRONG", "legacy-strong")
    monkeypatch.setenv("SOULMATE_MISTRAL_INPUT_PRICE_PER_MTOK", "9.0")
    monkeypatch.setenv("SOULMATE_MISTRAL_OUTPUT_PRICE_PER_MTOK", "18.0")
    s = Settings(data_dir=tmp_path, _env_file=None)
    assert s.chat_api_key == "legacy-key"
    assert s.chat_base_url == "https://legacy.test/v1"
    assert s.chat_model == "legacy-model"
    assert s.chat_model_strong == "legacy-strong"
    assert s.chat_input_price_per_mtok == pytest.approx(9.0)
    assert s.chat_output_price_per_mtok == pytest.approx(18.0)


def test_new_chat_env_wins_over_legacy(clean_chat_env, monkeypatch, tmp_path):
    monkeypatch.setenv("SOULMATE_MISTRAL_API_KEY", "legacy-key")
    monkeypatch.setenv("SOULMATE_CHAT_API_KEY", "new-key")
    monkeypatch.setenv("SOULMATE_CHAT_BASE_URL", "https://aistudio.test/v1beta/openai")
    monkeypatch.setenv("SOULMATE_CHAT_MODEL", "gemini-decision")
    s = Settings(data_dir=tmp_path, _env_file=None)
    assert s.chat_api_key == "new-key"
    assert s.chat_base_url == "https://aistudio.test/v1beta/openai"
    assert s.chat_model == "gemini-decision"


@respx.mock
async def test_chat_provider_request_shape(clean_chat_env, tmp_path):
    url = "https://chat.test/v1/chat/completions"
    route = respx.post(url).mock(
        return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(
                {"choice": "a", "confidence": 0.9, "rationale": "fits the tags"})}}],
            "usage": {"prompt_tokens": 1000, "completion_tokens": 500},
        })
    )
    settings = Settings(
        data_dir=tmp_path,
        _env_file=None,
        chat_base_url="https://chat.test/v1",
        chat_api_key="secret",
        chat_model="my-model",
        chat_input_price_per_mtok=1.0,
        chat_output_price_per_mtok=2.0,
    )
    provider = OpenAICompatProvider(settings)
    assert provider.name == "chat"
    assert provider.configured() is True

    req = DecisionRequest("classify", [Choice("a", "A"), Choice("b", "B")], {"x": 1})
    samples, cost, usage = await provider.decide(req, samples=2)

    assert route.call_count == 2
    assert [s.choice_id for s in samples] == ["a", "a"]
    assert usage["model"] == "my-model"
    # (1000 prompt * $1/M + 500 completion * $2/M) per sample, two samples
    assert cost == pytest.approx(0.004)

    request = route.calls[0].request
    assert request.headers["authorization"] == "Bearer secret"
    body = json.loads(request.content)
    assert body["model"] == "my-model"
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] == pytest.approx(0.7)
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][-1]["role"] == "user"
    user_payload = body["messages"][-1]["content"]
    assert "ABSTAIN" in user_payload and "classify" in user_payload
    await provider.client.aclose()


@respx.mock
async def test_chat_provider_generative_task(clean_chat_env, tmp_path):
    respx.post("https://chat.test/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={
            "choices": [{"message": {"content": json.dumps(
                {"value": {"entity": "BLACK TORCH"}, "confidence": 0.8, "rationale": "series"})}}],
        })
    )
    settings = Settings(data_dir=tmp_path, _env_file=None, chat_base_url="https://chat.test/v1",
                        chat_api_key="k", chat_model="m")
    provider = OpenAICompatProvider(settings)
    req = DecisionRequest("name_entity", None, {"item_name": "x"}, output_schema={"type": "object"})
    samples, _cost, _usage = await provider.decide(req, samples=1)
    assert samples[0].value == {"entity": "BLACK TORCH"}
    await provider.client.aclose()


async def test_engine_falls_back_through_provider_order(clean_chat_env, settings, rules, dbp):
    from app.decisions.engine import DecisionEngine

    rules.providers["fallback_order"] = ["chat", "systemone", "jev"]
    engine = DecisionEngine(settings, rules, dbp)
    # only `chat` is configured in the fixture (mistral_api_key -> chat_api_key)
    assert engine.configured_providers() == ["chat"]
    assert engine.active_provider() == ("chat", settings.chat_model)
