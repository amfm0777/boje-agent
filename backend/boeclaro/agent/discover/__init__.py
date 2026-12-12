"""Descubrimiento de PDF: sumario del BOE, boletín diario del BOJA, rastreo y listas de URL."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Discovered:
    """Un PDF candidato a ingesta, con lo que la fuente dice de él."""

    url: str
    source_id: str
    identifier: str | None = None
    title: str | None = None
    context: str | None = None  # texto de la página junto al enlace (BOJA: la disposición)

    def matches(self, terms: list[str]) -> bool:
        """Todos los términos aparecen en el título o el contexto (sin tildes ni mayúsculas)."""
        text = normalize(f"{self.title or ''} {self.context or ''}")
        return all(normalize(term) in text for term in terms)


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", plain).lower()


_TITLE = re.compile(
    r"\b((?:Resoluci[óo]n|Orden|Decreto|Decreto-ley|Ley|Acuerdo|Anuncio|Edicto|Correcci[óo]n)"
    r" de \d{1,2} de [a-z]+ de \d{4}[^.]{0,400}\.)"
)


def title_from_context(context: str) -> str | None:
    """Primer título de disposición que aparece en el texto (p. ej. «Resolución de …»)."""
    match = _TITLE.search(context)
    return match.group(1) if match else None
