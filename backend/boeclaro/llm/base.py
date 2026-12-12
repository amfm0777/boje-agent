"""Interfaz común de los proveedores LLM."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel

from boeclaro.config import LlmConfig


class LlmError(Exception):
    """Fallo del proveedor (red, credenciales, negativa, salida truncada…)."""


class InvalidOutputError(LlmError):
    """La respuesta no cumple el esquema; se puede reintentar indicando el error."""

    def __init__(self, error: str, raw: str | None = None) -> None:
        super().__init__(error)
        self.error = error
        self.raw = raw


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["user", "assistant"]
    content: str


@dataclass(frozen=True)
class LlmUsage:
    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: LlmUsage) -> LlmUsage:
        return LlmUsage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


@dataclass(frozen=True)
class LlmReply:
    """Respuesta en JSON (texto) que el llamador valida contra el esquema."""

    text: str
    model: str
    usage: LlmUsage = field(default_factory=LlmUsage)


class LlmClient(Protocol):
    @property
    def model(self) -> str: ...

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        """Pide una respuesta JSON que cumpla ``schema``."""
        ...


def make_client(config: LlmConfig) -> LlmClient:
    if config.provider == "anthropic":
        from boeclaro.llm.anthropic import AnthropicClient

        return AnthropicClient(config)
    from boeclaro.llm.openai_compat import OpenAICompatClient

    return OpenAICompatClient(config)
