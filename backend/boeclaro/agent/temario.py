"""Detección de convocatorias de oposición y extracción literal del temario, sin IA."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from boeclaro.agent.models import Document, Paragraph, document_title

_CONVOCA = re.compile(r"\bconvoca", re.IGNORECASE)
_NO_CONVOCA = re.compile(r"\bnombra|\brelaci[oó]n\b|\blistas?\b|\bdesiert", re.IGNORECASE)
_PLAZAS = re.compile(r"\bplazas?\b", re.IGNORECASE)
# El guion de «concurso-oposición» se pierde a veces al extraer el PDF.
_SISTEMA = re.compile(
    r"concurso\s*-?\s*oposici[oó]n|sistemas?\s+(?:selectivos?\s+)?de\s+oposici[oó]n",
    re.IGNORECASE,
)
_INICIO = re.compile(r"^(?:ANEXO\s+\w+\.?\s*)?(?:Programa|Temario)\.?$", re.IGNORECASE)
_FIN = re.compile(r"^ANEXO\b")
_TEMA = re.compile(r"^(?:Tema\s+)?(\d{1,3})\s*[.):–-]+\s+(?=\S)", re.IGNORECASE)
_BLOQUE = re.compile(r"^(?:Bloque|Parte|Materias|Grupo)\b[^.]*$", re.IGNORECASE)
MAX_ENCABEZADO = 120


class TemarioError(ValueError):
    """La numeración del temario no es continua: publicarlo daría un temario incompleto."""


class Tema(BaseModel):
    model_config = ConfigDict(frozen=True)

    bloque: str
    bloque_ord: int
    numero: int
    texto: str
    anchor: str

    @property
    def codigo(self) -> str:
        return f"{self.bloque_ord}-{self.numero}"


def es_oposicion(document: Document) -> bool:
    """Convoca plazas por oposición o concurso-oposición (no méritos, premios ni nombramientos)."""
    title = document_title(document)
    if not _CONVOCA.search(title) or _NO_CONVOCA.search(title):
        return False
    text = "\n".join(p.text for p in document.paragraphs)
    return bool(_PLAZAS.search(text) and _SISTEMA.search(text))


def rango_temario(document: Document) -> tuple[int, int] | None:
    """Índices [inicio, fin) de los párrafos del temario."""
    paras = document.paragraphs
    for i, para in enumerate(paras):
        if _INICIO.match(para.text.strip()):
            fin = next((j for j in range(i + 1, len(paras)) if _FIN.match(paras[j].text)), None)
            return i, fin if fin is not None else len(paras)
    return None


def _es_encabezado(paras: list[Paragraph], i: int) -> bool:
    text = paras[i].text.strip()
    if len(text) > MAX_ENCABEZADO or text.endswith("."):
        return False
    if _BLOQUE.match(text):
        return True
    siguiente = next((m for p in paras[i:] if (m := _TEMA.match(p.text))), None)
    return siguiente is not None and siguiente.group(1) == "1"


def extract_temario(document: Document) -> list[Tema]:
    """Temas literales en orden; une los que el PDF parte en varios párrafos."""
    rango = rango_temario(document)
    if rango is None:
        return []
    paras = document.paragraphs[rango[0] + 1 : rango[1]]
    temas: list[Tema] = []
    encabezados: list[str] = []
    bloque, bloque_ord, previo = "Temario", 0, 0
    for i, para in enumerate(paras):
        text = para.text.strip()
        match = _TEMA.match(text)
        if match is None:
            if _es_encabezado(paras, i):
                encabezados.append(text)
            elif temas:
                last = temas[-1]
                temas[-1] = last.model_copy(update={"texto": f"{last.texto} {text}"})
            continue
        numero = int(match.group(1))
        if encabezados or not temas:
            if numero not in (1, previo + 1):
                raise TemarioError(f"{para.anchor}: el bloque empieza en el tema {numero}")
            bloque = " · ".join(encabezados) or bloque
            bloque_ord += 1
            encabezados = []
        elif numero == 1 or numero > previo + 1:
            raise TemarioError(f"{para.anchor}: del tema {previo} se pasa al {numero}")
        elif numero <= previo:  # numeración interna de un tema: es continuación
            last = temas[-1]
            temas[-1] = last.model_copy(update={"texto": f"{last.texto} {text}"})
            continue
        previo = numero
        temas.append(
            Tema(
                bloque=bloque,
                bloque_ord=bloque_ord,
                numero=numero,
                texto=text[match.end() :],
                anchor=para.anchor,
            )
        )
    return temas
