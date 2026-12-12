"""Proveedor Anthropic (Claude) con salida estructurada validada por Pydantic."""

from __future__ import annotations

import os

import anthropic
from anthropic.types.beta import BetaMessageParam
from pydantic import BaseModel, ValidationError

from boeclaro.config import LlmConfig
from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmError, LlmReply, LlmUsage

# Si el modelo declina por política, el servidor reintenta en su modelo de respaldo.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _to_param(message: ChatMessage) -> BetaMessageParam:
    if message.role == "user":
        return {"role": "user", "content": message.content}
    return {"role": "assistant", "content": message.content}


class AnthropicClient:
    def __init__(self, config: LlmConfig, client: anthropic.Anthropic | None = None) -> None:
        self.config = config
        if client is None:
            api_key = os.environ.get(config.api_key_env)
            # Sin clave, el SDK usa ANTHROPIC_AUTH_TOKEN o el perfil de `ant auth login`.
            client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
        self._client = client

    @property
    def model(self) -> str:
        return self.config.model

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        params = [_to_param(m) for m in messages]
        try:
            response = self._client.beta.messages.parse(
                model=self.config.model,
                max_tokens=self.config.max_output_tokens,
                system=system,
                messages=params,
                output_format=schema,
                output_config={"effort": self.config.effort} if self.config.effort else {},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except ValidationError as exc:
            raise InvalidOutputError(str(exc)) from exc
        except anthropic.AuthenticationError as exc:
            raise LlmError(
                f"Credenciales de Anthropic no válidas: ejecuta `ant auth login` "
                f"o define {self.config.api_key_env}"
            ) from exc
        except anthropic.RateLimitError as exc:
            raise LlmError("Límite de peticiones de Anthropic alcanzado tras reintentos") from exc
        except anthropic.APIStatusError as exc:
            raise LlmError(
                f"Error de la API de Anthropic ({exc.status_code}): {exc.message}"
            ) from exc
        except anthropic.APIConnectionError as exc:
            raise LlmError(f"No se pudo conectar con Anthropic: {exc}") from exc

        if response.stop_reason == "refusal":
            category = response.stop_details.category if response.stop_details else None
            raise LlmError(f"El modelo declinó el resumen (categoría: {category})")
        if response.stop_reason == "max_tokens":
            raise LlmError("Respuesta truncada: aumenta llm.max_output_tokens")
        parsed = response.parsed_output
        if parsed is None:
            raise InvalidOutputError("La respuesta no contiene JSON válido")
        return LlmReply(
            text=parsed.model_dump_json(),
            model=response.model,
            usage=LlmUsage(response.usage.input_tokens, response.usage.output_tokens),
        )
