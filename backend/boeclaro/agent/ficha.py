"""Ficha extractiva sin IA: plazos, importes, fechas y entrada en vigor sacados con reglas.

Cada dato es un fragmento literal del documento con el ancla de su párrafo, así que se
puede comprobar en el original igual que las citas de los resúmenes.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict

from boeclaro.agent.models import Document

Kind = Literal["plazo", "importe", "vigor", "fecha", "recurso"]
KIND_ORDER: tuple[Kind, ...] = ("plazo", "importe", "vigor", "fecha", "recurso")
MAX_CONTEXT = 240

_MESES = (
    "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|"
    "noviembre|diciembre"
)
_NUM = (
    r"\d+|un|una|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|"
    r"quince|dieciséis|diecisiete|dieciocho|diecinueve|veinte|veinticinco|treinta|cuarenta|"
    r"cuarenta y cinco|sesenta|noventa"
)
_DURACION = re.compile(
    rf"\b(?:{_NUM})(?:\s*\(\d+\))?\s+(?:días|día|meses|mes|semanas|semana|años|año)"
    r"(?:\s+(?:hábiles|naturales))?\b",
    re.IGNORECASE,
)
_IMPORTE = re.compile(
    r"(?<![\d.,])(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?\s*(?:millones\s+de\s+)?(?:€|euros?\b|EUR\b)",
    re.IGNORECASE,
)
_FECHA = re.compile(rf"\b\d{{1,2}}(?:º|°)?\s+de\s+(?:{_MESES})\s+de\s+(\d{{4}})\b", re.IGNORECASE)
# «Ley 39/2015, de 1 de octubre de 2015», «Real Decreto 203/2021, de 30 de marzo de…»: fecha
# de una norma citada, no un dato del documento.
_NORMA_ANTES = re.compile(
    r"(?:ley|decreto|reglamento|orden|directiva|resolución|acuerdo)\b[^.;]{0,50},?\s*de\s*$",
    re.IGNORECASE,
)
_VIGOR = re.compile(r"entrar[áa]n? en vigor|surtir[áa]n? efectos?", re.IGNORECASE)
_PLAZO = re.compile(r"\bplazos?\b", re.IGNORECASE)
_RECURSO = re.compile(r"\brecurso\b", re.IGNORECASE)
_FRASES = re.compile(r"(?<=[.;])\s+(?=[A-ZÁÉÍÓÚÑ¿«(\d–-])")


class Dato(BaseModel):
    """Dato literal del documento con el párrafo del que sale."""

    model_config = ConfigDict(frozen=True)

    kind: Kind
    valor: str
    contexto: str
    anchor: str


def _frases(text: str) -> list[str]:
    return [f.strip() for f in _FRASES.split(text) if f.strip()]


def _recorta(frase: str) -> str:
    return frase if len(frase) <= MAX_CONTEXT else frase[: MAX_CONTEXT - 1].rstrip() + "…"


def _datos_de_frase(frase: str, anchor: str, year: int) -> list[Dato]:
    datos: list[Dato] = []
    contexto = _recorta(frase)
    if _PLAZO.search(frase):
        kind: Kind = "recurso" if _RECURSO.search(frase) else "plazo"
        for m in _DURACION.finditer(frase):
            datos.append(Dato(kind=kind, valor=m.group(0), contexto=contexto, anchor=anchor))
    for m in _IMPORTE.finditer(frase):
        datos.append(Dato(kind="importe", valor=m.group(0), contexto=contexto, anchor=anchor))
    if _VIGOR.search(frase):
        datos.append(Dato(kind="vigor", valor="Entrada en vigor", contexto=contexto, anchor=anchor))
    # «El plazo … será hasta el 22 de enero de 2027»: la fecha es el fin de un plazo.
    fecha_kind: Kind = "plazo" if _PLAZO.search(frase) and not _RECURSO.search(frase) else "fecha"
    for m in _FECHA.finditer(frase):
        if int(m.group(1)) < year - 1 or _NORMA_ANTES.search(frase[: m.start()]):
            continue
        datos.append(Dato(kind=fecha_kind, valor=m.group(0), contexto=contexto, anchor=anchor))
    return datos


def _clave(dato: Dato) -> tuple[str, ...]:
    """Importes y fechas se repiten a lo largo del texto: basta la primera aparición.
    Un mismo plazo en párrafos distintos puede referirse a trámites distintos."""
    if dato.kind in ("importe", "fecha"):
        return (dato.kind, dato.valor.lower())
    return (dato.kind, dato.valor.lower(), dato.anchor)


def extract_ficha(document: Document, max_per_kind: int = 8) -> list[Dato]:
    """Datos clave del documento en orden de lectura, agrupados por tipo y sin repetir."""
    year = document.fetched_at.year
    seen: set[tuple[str, ...]] = set()
    by_kind: dict[Kind, list[Dato]] = {k: [] for k in KIND_ORDER}
    for para in document.paragraphs:
        for frase in _frases(para.text):
            for dato in _datos_de_frase(frase, para.anchor, year):
                key = _clave(dato)
                if key in seen or len(by_kind[dato.kind]) >= max_per_kind:
                    continue
                seen.add(key)
                by_kind[dato.kind].append(dato)
    return [d for k in KIND_ORDER for d in by_kind[k]]
