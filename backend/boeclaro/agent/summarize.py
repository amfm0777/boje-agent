"""Resumen en lenguaje llano con citas a párrafos (README §4.4)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import ValidationError

from boeclaro.agent.models import Document, Paragraph
from boeclaro.agent.summary_models import Resumen, StoredSummary
from boeclaro.agent.verify import verify
from boeclaro.config import LlmConfig, SummaryConfig
from boeclaro.llm.base import ChatMessage, InvalidOutputError, LlmClient, LlmUsage

log = logging.getLogger(__name__)

PROMPT_VERSION = "resumen-v1"
CHARS_PER_TOKEN = 3.5  # estimación conservadora para texto jurídico en español
PROMPT_OVERHEAD_TOKENS = 3_000

_READING_LEVEL = {
    "calle": (
        "Escribe para una persona sin formación jurídica: frases cortas, sin latinajos ni "
        "jerga. Si un término técnico es inevitable, explícalo entre paréntesis."
    ),
    "tecnico": "Escribe con precisión técnica, para profesionales del derecho y la gestión.",
}

_FIELDS = {
    "que_es": "qué es la disposición",
    "a_quien_afecta": "a quién afecta",
    "que_cambia": "qué cambia",
    "plazos": "plazos (en «plazos»)",
    "cuantias": "cuantías (en «cuantias»)",
    "entrada_en_vigor": "entrada en vigor (en «entrada_en_vigor»)",
}


class SummarizeError(Exception):
    """No se obtuvo un resumen válido tras los reintentos."""


def system_prompt(summary: SummaryConfig) -> str:
    fields = ", ".join(_FIELDS.get(f, f) for f in summary.include_fields)
    return f"""Eres el redactor de BOE·BOJA Claro, que explica boletines oficiales en \
lenguaje claro.

Recibirás los metadatos de una disposición y sus párrafos, cada uno precedido de su ancla \
entre corchetes, por ejemplo: [BOE-A-2026-21345#p3-12] texto del párrafo.

Reglas:
- {_READING_LEVEL[summary.reading_level]}
- No inventes nada. Cada punto, plazo, cuantía y entrada en vigor debe llevar al menos una \
cita: el ancla exacta del párrafo que lo respalda y una cita literal breve (máximo 25 \
palabras) copiada de ese mismo párrafo, sin cambiar ninguna palabra.
- Usa solo anclas que aparezcan en el texto. Si no encuentras respaldo para algo, no lo digas.
- Como mucho {summary.max_points} puntos. Cubre, cuando el documento lo trate: {fields}.
- Si el documento no afecta a ciudadanos de a pie (por ejemplo, un nombramiento), dilo en \
«en_una_frase» y deja «puntos» con uno o ningún elemento.
- Fechas en formato AAAA-MM-DD; si no hay fecha concreta, null.
- Es información orientativa: no des consejos legales ni recomendaciones personales.
- Escribe en español."""


def render_paragraphs(paragraphs: list[Paragraph]) -> str:
    return "\n".join(f"[{p.anchor}] {p.text}" for p in paragraphs)


def _metadata(document: Document) -> str:
    title = next((p.text for p in document.paragraphs[:8] if len(p.text) > 60), "")
    lines = [f"Identificador: {document.id}", f"Páginas: {document.pages}"]
    if document.url:
        lines.append(f"Fuente: {document.url}")
    if title:
        lines.append(f"Título (del propio texto): {title}")
    return "\n".join(lines)


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1


def split_chunks(paragraphs: list[Paragraph], budget_tokens: int) -> list[list[Paragraph]]:
    """Trocea por secciones (cambio de encabezado de primer nivel) sin pasar del presupuesto."""
    chunks: list[list[Paragraph]] = []
    current: list[Paragraph] = []
    used = 0
    for para in paragraphs:
        cost = estimate_tokens(f"[{para.anchor}] {para.text}\n")
        section_start = bool(current) and para.heading_path[:1] != current[-1].heading_path[:1]
        if current and (
            used + cost > budget_tokens or (section_start and used > budget_tokens // 2)
        ):
            chunks.append(current)
            current, used = [], 0
        current.append(para)
        used += cost
    if current:
        chunks.append(current)
    return chunks


@dataclass
class _Call:
    resumen: Resumen
    usage: LlmUsage
    model: str


class Summarizer:
    def __init__(self, client: LlmClient, llm: LlmConfig, summary: SummaryConfig) -> None:
        self.client = client
        self.llm = llm
        self.summary = summary
        self.system = system_prompt(summary)

    def _ask(self, user: str) -> _Call:
        """Pide el JSON y, si no valida, reintenta explicando el error al modelo."""
        messages = [ChatMessage("user", user)]
        usage = LlmUsage()
        last_error = ""
        for attempt in range(1, self.llm.max_attempts + 1):
            try:
                reply = self.client.complete_json(
                    system=self.system, messages=messages, schema=Resumen
                )
                usage = usage + reply.usage
                return _Call(Resumen.model_validate_json(reply.text), usage, reply.model)
            except InvalidOutputError as exc:
                last_error, raw = exc.error, exc.raw
            except ValidationError as exc:
                last_error, raw = str(exc), reply.text
            log.warning("Resumen no válido (intento %d): %s", attempt, last_error[:200])
            if raw:
                messages.append(ChatMessage("assistant", raw))
            messages.append(
                ChatMessage(
                    "user",
                    "Tu respuesta no cumple el esquema JSON pedido. Error:\n"
                    f"{last_error[:2000]}\nDevuelve de nuevo el resumen completo corregido.",
                )
            )
        raise SummarizeError(
            f"Sin resumen válido tras {self.llm.max_attempts} intentos: {last_error[:500]}"
        )

    def _direct(self, document: Document, paragraphs: list[Paragraph], note: str = "") -> _Call:
        user = f"{_metadata(document)}\n{note}\nTexto:\n{render_paragraphs(paragraphs)}"
        return self._ask(user)

    def run(self, document: Document) -> StoredSummary:
        budget = self.llm.max_input_tokens - PROMPT_OVERHEAD_TOKENS
        chunks = split_chunks(document.paragraphs, budget)
        if len(chunks) == 1:
            call = self._direct(document, document.paragraphs)
        else:
            call = self._map_reduce(document, chunks)
        return StoredSummary(
            doc_id=document.id,
            model=call.model,
            prompt_version=PROMPT_VERSION,
            created_at=datetime.now(UTC),
            input_tokens=call.usage.input_tokens,
            output_tokens=call.usage.output_tokens,
            chunks=len(chunks),
            resumen=call.resumen,
            points=verify(call.resumen, document.paragraphs),
        )

    def _map_reduce(self, document: Document, chunks: list[list[Paragraph]]) -> _Call:
        log.info("%s: documento largo, resumen por %d fragmentos", document.id, len(chunks))
        partials: list[Resumen] = []
        usage = LlmUsage()
        for i, chunk in enumerate(chunks, start=1):
            note = (
                f"Este es el fragmento {i} de {len(chunks)} del documento. Resume solo este "
                "fragmento; conserva las anclas exactas en las citas."
            )
            call = self._direct(document, chunk, note)
            partials.append(call.resumen)
            usage = usage + call.usage
        merged = json.dumps([p.model_dump() for p in partials], ensure_ascii=False)
        final = self._ask(
            f"{_metadata(document)}\n"
            f"Estos son los resúmenes parciales de los {len(chunks)} fragmentos del documento, "
            "en orden. Fúndelos en un único resumen del documento completo. Usa solo la "
            "información y las citas (ancla y cita literal) que aparecen en ellos, sin "
            f"modificarlas.\n{merged}"
        )
        return _Call(final.resumen, usage + final.usage, final.model)
