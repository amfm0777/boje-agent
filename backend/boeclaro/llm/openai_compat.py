"""Proveedor OpenAI-compatible (Ollama, vLLM, LM Studio…) por HTTP."""

from __future__ import annotations

import os
from typing import Any

import httpx
from pydantic import BaseModel

from boeclaro.config import LlmConfig
from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmError, LlmReply, LlmUsage


class OpenAICompatClient:
    def __init__(self, config: LlmConfig, client: httpx.Client | None = None) -> None:
        if config.base_url is None:
            raise LlmError("base_url es obligatorio con provider 'openai_compatible'")
        self.config = config
        self._url = str(config.base_url).rstrip("/") + "/chat/completions"
        headers = {}
        api_key = os.environ.get(config.api_key_env)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = client or httpx.Client(headers=headers, timeout=600)

    @property
    def model(self) -> str:
        return self.config.model

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        body: dict[str, Any] = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": schema.model_json_schema()},
            },
        }
        try:
            response = self._client.post(self._url, json=body)
            response.raise_for_status()
            data: dict[str, Any] = response.json()
        except httpx.HTTPStatusError as exc:
            raise LlmError(
                f"{self._url} respondió HTTP {exc.response.status_code}: {exc.response.text[:300]}"
            ) from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise LlmError(f"Fallo al llamar a {self._url}: {exc}") from exc

        try:
            choice = data["choices"][0]
            text = choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LlmError(f"Respuesta inesperada de {self._url}") from exc
        if choice.get("finish_reason") == "length":
            raise LlmError("Respuesta truncada: aumenta llm.max_output_tokens")
        if not isinstance(text, str) or not text.strip():
            raise InvalidOutputError("Respuesta vacía", raw=None)
        usage = data.get("usage") or {}
        return LlmReply(
            text=text,
            model=str(data.get("model", self.config.model)),
            usage=LlmUsage(
                int(usage.get("prompt_tokens", 0)), int(usage.get("completion_tokens", 0))
            ),
        )
