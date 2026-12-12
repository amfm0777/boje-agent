"""Verificación de citas: el ancla existe y la cita aparece en su párrafo."""

from __future__ import annotations

import re

from rapidfuzz import fuzz

from boeclaro.agent.models import Paragraph
from boeclaro.agent.summary_models import (
    Cita,
    PointKind,
    Resumen,
    VerifiedCitation,
    VerifiedPoint,
)

MIN_SCORE = 85.0  # coincidencia aproximada mínima (0-100)

_QUOTES = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-"})
_SPACES = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _SPACES.sub(" ", text.translate(_QUOTES)).strip().lower()


def verify_citation(cita: Cita, paragraphs: dict[str, Paragraph]) -> VerifiedCitation:
    paragraph = paragraphs.get(cita.ancla.strip())
    quote = normalize(cita.quote)
    if paragraph is None or not quote:
        return VerifiedCitation(anchor=cita.ancla, quote=cita.quote, score=0.0, valid=False)
    score = round(float(fuzz.partial_ratio(quote, normalize(paragraph.text))), 1)
    return VerifiedCitation(
        anchor=paragraph.anchor, quote=cita.quote, score=score, valid=score >= MIN_SCORE
    )


def _items(resumen: Resumen) -> list[tuple[PointKind, str, list[Cita]]]:
    items: list[tuple[PointKind, str, list[Cita]]] = []
    items += [("punto", p.texto, p.citas) for p in resumen.puntos]
    for plazo in resumen.plazos:
        rango = " – ".join(f for f in (plazo.desde, plazo.hasta) if f)
        items.append(("plazo", f"{plazo.que}{f': {rango}' if rango else ''}", plazo.citas))
    items += [("cuantia", c.descripcion, c.citas) for c in resumen.cuantias]
    if resumen.entrada_en_vigor is not None:
        vigor = resumen.entrada_en_vigor
        items.append(("vigor", vigor.descripcion, vigor.citas))
    return items


def verify(resumen: Resumen, paragraphs: list[Paragraph]) -> list[VerifiedPoint]:
    """Un punto queda verificado si al menos una de sus citas es válida."""
    by_anchor = {p.anchor: p for p in paragraphs}
    points: list[VerifiedPoint] = []
    for ord_, (kind, text, citas) in enumerate(_items(resumen), start=1):
        checked = [verify_citation(c, by_anchor) for c in citas]
        points.append(
            VerifiedPoint(
                ord=ord_,
                kind=kind,
                text=text,
                verified=any(c.valid for c in checked),
                citations=checked,
            )
        )
    return points
