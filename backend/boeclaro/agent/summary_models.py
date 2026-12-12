"""Contrato JSON del resumen (README §4.4) y resultado verificado."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Cita(_Strict):
    ancla: str = Field(description="Ancla exacta del párrafo, p. ej. BOE-A-2026-21345#p3-12")
    quote: str = Field(description="Cita literal breve (máx. 25 palabras) del párrafo citado")


class Punto(_Strict):
    texto: str
    citas: list[Cita]


class Plazo(_Strict):
    que: str
    desde: str | None = Field(description="Fecha AAAA-MM-DD o null")
    hasta: str | None = Field(description="Fecha AAAA-MM-DD o null")
    citas: list[Cita]


class Cuantia(_Strict):
    descripcion: str
    importe: float | None
    moneda: str | None
    periodicidad: str | None
    citas: list[Cita]


class EntradaEnVigor(_Strict):
    fecha: str | None = Field(description="Fecha AAAA-MM-DD o null")
    descripcion: str
    citas: list[Cita]


TipoDisposicion = Literal[
    "ayuda", "obligacion", "prohibicion", "nombramiento", "convocatoria", "otro"
]


class Resumen(_Strict):
    titulo_llano: str
    en_una_frase: str
    tipo: TipoDisposicion
    a_quien_afecta: list[str]
    puntos: list[Punto]
    plazos: list[Plazo]
    cuantias: list[Cuantia]
    entrada_en_vigor: EntradaEnVigor | None


PointKind = Literal["punto", "plazo", "cuantia", "vigor"]


class VerifiedCitation(BaseModel):
    anchor: str
    quote: str
    score: float
    valid: bool


class VerifiedPoint(BaseModel):
    ord: int
    kind: PointKind
    text: str
    verified: bool
    citations: list[VerifiedCitation]


class StoredSummary(BaseModel):
    """Resumen guardado: el JSON del modelo más la verificación de cada punto."""

    doc_id: str
    model: str
    prompt_version: str
    created_at: datetime
    input_tokens: int
    output_tokens: int
    chunks: int
    resumen: Resumen
    points: list[VerifiedPoint]

    @property
    def unverified(self) -> int:
        return sum(not p.verified for p in self.points)
