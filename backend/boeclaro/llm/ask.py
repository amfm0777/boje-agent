"""Petición de JSON con reintentos y lectura de prompts de la plantilla."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from pydantic import BaseModel, ValidationError

from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmClient, LlmError

log = logging.getLogger(__name__)


def load_prompt(path: Path, name: str) -> str:
    """Texto entre ``<!-- prompt:name -->`` y ``<!-- /prompt -->`` de la plantilla."""
    text = path.read_text(encoding="utf-8")
    match = re.search(rf"<!-- prompt:{re.escape(name)} -->\n(.*?)\n<!-- /prompt -->", text, re.S)
    if match is None:
        raise ValueError(f"{path} no contiene el prompt '{name}'")
    return match.group(1).strip()


def ask_json[T: BaseModel](
    client: LlmClient, *, system: str, user: str, schema: type[T], max_attempts: int
) -> tuple[T, str]:
    """Devuelve el objeto validado y el modelo; reintenta explicando el error."""
    messages = [ChatMessage("user", user)]
    error = ""
    for attempt in range(1, max_attempts + 1):
        raw: str | None = None
        try:
            reply = client.complete_json(system=system, messages=messages, schema=schema)
            raw = reply.text
            return schema.model_validate_json(raw), reply.model
        except InvalidOutputError as exc:
            error, raw = exc.error, exc.raw
        except ValidationError as exc:
            error = str(exc)
        log.warning("JSON no válido (intento %d): %s", attempt, error[:200])
        if raw:
            messages.append(ChatMessage("assistant", raw))
        messages.append(
            ChatMessage(
                "user",
                f"Tu respuesta no cumple el esquema JSON pedido. Error:\n{error[:2000]}\n"
                "Devuelve de nuevo el objeto completo corregido.",
            )
        )
    raise LlmError(f"Sin JSON válido tras {max_attempts} intentos: {error[:500]}")
