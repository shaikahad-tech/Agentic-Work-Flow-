"""
LLM provider abstraction.

A single unified interface (`chat_completion`) that routes to OpenAI,
Anthropic, or Google Gemini based on the model name.  All HTTP calls go
through httpx so no provider-specific SDK is required.

Every provider implementation returns a plain string — the text content of
the assistant's reply — so the execution engine never has to know which
provider it's talking to.
"""

from __future__ import annotations

import re
from json import JSONDecodeError
from typing import Any

import httpx

# ---------------------------------------------------------------------------
# Provider routing
# ---------------------------------------------------------------------------

def _provider_for(model: str) -> str:
    """Return the provider name for a given model id."""
    m = (model or "").lower()
    if m.startswith("gpt") or m.startswith("o1") or m.startswith("o3") or m.startswith("o4") or m.startswith("text-embedding"):
        return "openai"
    if m.startswith("claude"):
        return "anthropic"
    if m.startswith("gemini"):
        return "google"
    # default to OpenAI-compatible
    return "openai"


# ---------------------------------------------------------------------------
# OpenAI
# ---------------------------------------------------------------------------

def _openai_chat(
    client: httpx.Client,
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    temperature: float,
    max_tokens: int,
) -> str:
    messages: list[dict[str, Any]] = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    resp = client.post(
        "https://api.openai.com/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    return data["choices"][0]["message"]["content"]


# ---------------------------------------------------------------------------
# Anthropic
# ---------------------------------------------------------------------------

def _anthropic_chat(
    client: httpx.Client,
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    temperature: float,
    max_tokens: int,
) -> str:
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "Content-Type": "application/json",
    }
    body: dict[str, Any] = {
        "model": model,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        body["system"] = system

    resp = client.post(
        "https://api.anthropic.com/v1/messages",
        headers=headers,
        json=body,
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    # Anthropic returns a list of content blocks
    parts = [b.get("text", "") for b in data.get("content", []) if b.get("type") == "text"]
    return "".join(parts)


# ---------------------------------------------------------------------------
# Google Gemini
# ---------------------------------------------------------------------------

def _google_chat(
    client: httpx.Client,
    api_key: str,
    model: str,
    system: str,
    prompt: str,
    temperature: float,
    max_tokens: int,
) -> str:
    if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]*", model):
        raise ValueError("Invalid Gemini model ID.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

    generation_config: dict[str, Any] = {
        "temperature": temperature,
        "maxOutputTokens": max_tokens,
    }
    thinking_level = {
        "gemini-3.5-flash-lite": "MINIMAL",
        "gemini-3.8-flash": "LOW",
    }.get(model)
    if thinking_level:
        generation_config["thinkingConfig"] = {"thinkingLevel": thinking_level}

    body: dict[str, Any] = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation_config,
    }
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}

    resp = client.post(
        url,
        headers={"x-goog-api-key": api_key},
        json=body,
        timeout=120,
    )
    resp.raise_for_status()
    data = resp.json()
    candidates = data.get("candidates", [])
    if not candidates:
        return ""
    parts = candidates[0].get("content", {}).get("parts", [])
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


# ---------------------------------------------------------------------------
# Anti-fake guard
#
# The pipeline must only ever return text produced by a real provider call.
# A placeholder / sentinel key (e.g. the UI hint "sk-...") would otherwise be
# sent to the provider and, depending on the provider, could look like a
# working run.  Reject such keys up front so the pipeline fails loudly instead
# of pretending to run against a real account.
# ---------------------------------------------------------------------------

_PLACEHOLDER_KEYS = frozenset({
    "sk-...", "sk-ant-...", "aiza...",
    "your-api-key", "your_api_key", "api-key", "apikey",
    "changeme", "change-me", "replace-me", "placeholder",
    "none", "null", "xxx", "todo",
})


def _is_placeholder_key(key: str) -> bool:
    """True if ``key`` is obviously a stand-in rather than a real API key.

    Real provider keys never contain an ellipsis, and the exact strings below
    are UI hints or common dummy values — never valid credentials.
    """
    lowered = key.lower()
    return "..." in key or "…" in key or lowered in _PLACEHOLDER_KEYS


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def chat_completion(
    api_keys: dict[str, str],
    model: str,
    system: str,
    prompt: str,
    temperature: float = 0.7,
    max_tokens: int = 256,
) -> str:
    """Call the right LLM provider and return the assistant's text reply.

    ``api_keys`` is a dict with keys ``openai``, ``anthropic``, ``google``
    (any subset may be present; only the key for the routed provider is used).
    """
    if not isinstance(model, str) or not model:
        raise ValueError("Choose an LLM model.")
    provider = _provider_for(model)
    key = (api_keys.get(provider) or "").strip()
    if not key:
        raise ValueError(
            f"No API key configured for provider '{provider}'. "
            f"Set the {provider} API key in the UI settings panel."
        )
    if _is_placeholder_key(key):
        raise ValueError(
            f"The {provider} API key looks like a placeholder, not a real key. "
            f"Enter your real {provider} API key in Settings — the pipeline only "
            f"runs against live providers."
        )

    completion = {
        "openai": _openai_chat,
        "anthropic": _anthropic_chat,
        "google": _google_chat,
    }[provider]
    try:
        with httpx.Client() as client:
            output = completion(client, key, model, system, prompt, temperature, max_tokens)
    except httpx.HTTPStatusError as error:
        raise ValueError(f"{provider} rejected the request (HTTP {error.response.status_code}).") from None
    except httpx.TimeoutException:
        raise ValueError(f"{provider} timed out.") from None
    except httpx.RequestError:
        raise ValueError(f"Could not reach {provider}.") from None
    except (TypeError, KeyError, IndexError, AttributeError, JSONDecodeError):
        raise ValueError(f"{provider} returned an unexpected response.") from None
    if not isinstance(output, str) or not output.strip():
        raise ValueError(f"{provider} returned no text. Check the prompt or increase Max Tokens.")
    return output


# ---------------------------------------------------------------------------
# Model catalogue
# ---------------------------------------------------------------------------

AVAILABLE_MODELS = {
    "openai": [
        "gpt-4o",
        "gpt-4o-mini",
        "gpt-4-turbo",
        "gpt-3.5-turbo",
    ],
    "anthropic": [
        "claude-sonnet-4-6",
        "claude-haiku-4-5-20251001",
    ],
    "google": [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
    ],
}

ALL_MODELS = [m for models in AVAILABLE_MODELS.values() for m in models]
