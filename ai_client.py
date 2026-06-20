"""DeepSeek chat client helpers."""

from __future__ import annotations

import os
from collections.abc import Generator
from datetime import datetime, timezone

from dotenv import load_dotenv
from openai import APIConnectionError, APIError, APITimeoutError, OpenAI, Stream

DEFAULT_SYSTEM_PROMPT = "You are a helpful desktop pet assistant."


def _get_required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Missing required environment variable: {name}")
    return value


def _build_date_context() -> str:
    now = datetime.now(timezone.utc)
    local_now = datetime.now()
    offset = local_now.utcoffset()
    hours = round((offset.total_seconds() if offset else 0) / 3600)
    tz_str = f"UTC{hours:+d}" if hours else "UTC"
    return (
        f"[当前时间: {local_now.strftime('%Y年%m月%d日 %H:%M')} "
        f"({tz_str}), 星期{['一','二','三','四','五','六','日'][local_now.weekday()]}]"
    )


def _build_client_and_messages(
    user_message: str, system_prompt: str | None
) -> tuple[OpenAI, str, list[dict[str, str]]]:
    if not user_message.strip():
        raise ValueError("user_message must not be empty")

    load_dotenv()

    api_key = _get_required_env("DEEPSEEK_API_KEY")
    base_url = _get_required_env("DEEPSEEK_BASE_URL")
    model = _get_required_env("DEEPSEEK_MODEL")

    client = OpenAI(api_key=api_key, base_url=base_url)
    date_context = _build_date_context()
    base_prompt = system_prompt or os.getenv("DEEPSEEK_SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT
    messages = [
        {"role": "system", "content": f"{base_prompt}\n{date_context}"},
        {"role": "user", "content": user_message},
    ]
    return client, model, messages


def ask_deepseek(user_message: str, system_prompt: str | None = None) -> str:
    """Send a user message to DeepSeek and return the assistant text."""

    client, model, messages = _build_client_and_messages(user_message, system_prompt)

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            timeout=30,
        )
    except (APIConnectionError, APITimeoutError) as exc:
        raise RuntimeError("DeepSeek request failed. Check your network connection.") from exc
    except APIError as exc:
        raise RuntimeError(f"DeepSeek API error: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Unexpected DeepSeek client error: {exc}") from exc

    if not response.choices:
        raise RuntimeError("DeepSeek returned no choices.")

    content = response.choices[0].message.content
    if not content or not content.strip():
        raise RuntimeError("DeepSeek returned an empty response.")

    return content.strip()


def ask_deepseek_stream(
    user_message: str, system_prompt: str | None = None
) -> Generator[str, None, None]:
    """Stream DeepSeek response, yielding text chunks as they arrive."""

    client, model, messages = _build_client_and_messages(user_message, system_prompt)

    try:
        stream: Stream = client.chat.completions.create(
            model=model,
            messages=messages,
            timeout=30,
            stream=True,
        )
    except (APIConnectionError, APITimeoutError) as exc:
        raise RuntimeError("DeepSeek request failed. Check your network connection.") from exc
    except APIError as exc:
        raise RuntimeError(f"DeepSeek API error: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Unexpected DeepSeek client error: {exc}") from exc

    for chunk in stream:
        delta = chunk.choices[0].delta if chunk.choices else None
        if delta and delta.content:
            yield delta.content
