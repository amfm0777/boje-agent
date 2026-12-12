"""Descubrimiento de PDF: sumario del BOE, boletín diario del BOJA, rastreo y listas de URL."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Discovered:
    """Un PDF candidato a ingesta, con lo que la fuente dice de él."""

    url: str
    source_id: str
    identifier: str | None = None
    title: str | None = None
