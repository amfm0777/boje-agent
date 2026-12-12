"""Proveedor OpenAI-compatible (Gemini, Groq, Ollama, vLLM, LM Studio…) por HTTP."""

from __future__ import annotations

import copy
import json
import logging
import os
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import BaseModel

from boeclaro.config import LlmConfig
from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmError, LlmReply, LlmUsage

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}
MAX_WAIT_S = 120.0


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Sustituye los ``$ref`` a ``$defs`` por su definición (Gemini y Groq no los resuelven)."""
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                return resolve(copy.deepcopy(defs[ref.removeprefix("#/$defs/")]))
            return {k: resolve(v) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    result: dict[str, Any] = resolve(schema)
    return result


def _retry_after(response: httpx.Response, attempt: int) -> float:
    value = response.headers.get("Retry-After", "")
    try:
        wait = float(value)
    except ValueError:
        wait = 2.0 ** (attempt + 1)
    return min(max(wait, 1.0), MAX_WAIT_S)


class OpenAICompatClient:
    def __init__(
        self,
        config: LlmConfig,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if config.base_url is None:
            raise LlmError("base_url es obligatorio con provider 'openai_compatible'")
        self.config = config
        self._url = str(config.base_url).rstrip("/") + "/chat/completions"
        headers = {}
        api_key = os.environ.get(config.api_key_env)
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._client = client or httpx.Client(headers=headers, timeout=600)
        self._sleep = sleep

    @property
    def model(self) -> str:
        return self.config.model

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        json_schema = inline_refs(schema.model_json_schema())
        if self.config.response_format == "json_schema":
            response_format: dict[str, Any] = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": json_schema},
            }
        else:
            response_format = {"type": "json_object"}
            system += (
                "\n\nResponde solo con un objeto JSON válido que cumpla este esquema:\n"
                + json.dumps(json_schema, ensure_ascii=False)
            )
        body: dict[str, Any] = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "max_tokens": self.config.max_output_tokens,
            "messages": [{"role": "system", "content": system}]
            + [{"role": m.role, "content": m.content} for m in messages],
            "response_format": response_format,
        }
        data = self._post(body)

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

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        for attempt in range(self.config.rate_limit_retries + 1):
            try:
                response = self._client.post(self._url, json=body)
            except httpx.HTTPError as exc:
                raise LlmError(f"Fallo al llamar a {self._url}: {exc}") from exc
            if response.status_code in RETRY_STATUS and attempt < self.config.rate_limit_retries:
                wait = _retry_after(response, attempt)
                log.warning("HTTP %s; reintento en %.0f s", response.status_code, wait)
                self._sleep(wait)
                continue
            if response.status_code >= 400:
                raise LlmError(
                    f"{self._url} respondió HTTP {response.status_code}: {response.text[:300]}"
                )
            try:
                data: dict[str, Any] = response.json()
            except ValueError as exc:
                raise LlmError(f"{self._url} no devolvió JSON: {exc}") from exc
            return data
        raise LlmError(f"{self._url}: límite de uso agotado tras varios reintentos")
