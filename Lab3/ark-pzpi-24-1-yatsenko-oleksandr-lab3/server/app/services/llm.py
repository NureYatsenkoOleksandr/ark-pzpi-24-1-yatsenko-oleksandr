"""Client of a language model with an OpenAI-compatible /chat/completions endpoint."""

import json

import httpx

from ..config import get_settings
from .prompts import ACT_SYSTEM_PROMPT


class LlmError(Exception):
    """The model is unavailable or its reply cannot be used."""


def is_enabled() -> bool:
    config = get_settings()
    return bool(config.llm_base_url and config.llm_model)


def generate_act(facts: dict, transport: httpx.BaseTransport | None = None) -> str:
    """Ask the model for the text of an act. The transport is replaced in tests."""
    try:
        with httpx.Client(timeout=get_settings().llm_timeout_s, transport=transport) as client:
            response = client.post(_endpoint(), json=_payload(facts), headers=_headers())
            response.raise_for_status()
            return _extract_act(response.json())
    except httpx.HTTPError as error:
        raise LlmError(f"сервіс LLM недоступний: {type(error).__name__}") from error
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise LlmError("відповідь LLM має хибний формат") from error


def _endpoint() -> str:
    return get_settings().llm_base_url.rstrip("/") + "/chat/completions"


def _headers() -> dict[str, str]:
    api_key = get_settings().llm_api_key
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _payload(facts: dict) -> dict:
    return {
        "model": get_settings().llm_model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": ACT_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
        ],
    }


def _extract_act(reply: dict) -> str:
    content = json.loads(reply["choices"][0]["message"]["content"])
    act = content["act"]
    if not isinstance(act, str) or not act.strip():
        raise LlmError("LLM повернула порожній текст")
    return act.strip()
