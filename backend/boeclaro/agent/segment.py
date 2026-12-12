"""Segmentación de líneas en párrafos lógicos con ancla estable."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from boeclaro.agent.models import Box, Line, Paragraph

PARAGRAPH_SEPARATOR = "\n\n"
INDENT_PT = 6.0  # sangría mínima que marca inicio de párrafo
GAP_RATIO = 0.6  # salto vertical, en alturas de línea, que separa párrafos
SHORT_LINE_RATIO = 0.12  # una línea que acaba antes de este margen derecho es "corta"

_UNITS = (
    "primer[oa]|segund[oa]|tercer[oa]|cuart[oa]|quint[oa]|sext[oa]|s[ée]ptim[oa]|"
    "octav[oa]|noven[oa]"
)
# Los compuestos van primero para que "Decimotercera." no se quede en "Décimo".
_ORDINALS = (
    rf"d[ée]cimo(?:{_UNITS})|decimoctav[oa]|"
    rf"(?:vig|trig)[ée]sim[oa](?: (?:{_UNITS}))?|"
    rf"{_UNITS}|d[ée]cim[oa]|und[ée]cim[oa]|duod[ée]cim[oa]|[úu]nic[oa]"
)
# Patrones jurídicos que abren párrafo. El grupo "label" da la etiqueta del encabezado.
_HEADINGS: list[tuple[int, re.Pattern[str]]] = [
    (
        0,
        re.compile(r"^(?P<label>T[ÍI]TULO [IVXLC\d]+|T[íi]tulo [IVXLC\d]+|T[ÍI]TULO PRELIMINAR)\b"),
    ),
    (1, re.compile(r"^(?P<label>CAP[ÍI]TULO [IVXLC\d]+|Cap[íi]tulo [IVXLC\d]+)\b")),
    (2, re.compile(r"^(?P<label>SECCI[ÓO]N \d+\.?ª?|Secci[óo]n \d+\.?ª?)(?=[\s.]|$)")),
    (3, re.compile(r"^(?P<label>Art[íi]culo \d+(?: (?:bis|ter))?)\.")),
    (
        3,
        re.compile(
            r"^(?P<label>Disposici[óo]n (?:adicional|transitoria|derogatoria|final)"
            rf"(?: (?:{_ORDINALS}))?)\b",
            re.IGNORECASE,
        ),
    ),
    (3, re.compile(rf"^(?P<label>Base (?:{_ORDINALS}|\d+))\b", re.IGNORECASE)),
    (3, re.compile(r"^(?P<label>ANEXO(?: [IVXLC\d]+)?|Anexo(?: [IVXLC\d]+)?)(?=[\s.:]|$)")),
    (3, re.compile(rf"^(?P<label>(?:{_ORDINALS}))\.", re.IGNORECASE)),
]
_LIST_START = re.compile(r"^(\d{1,3}(\.\d{1,3})*[.)º]|[a-zñ]\)|[–—•-]) ")
_TERMINAL = (".", ":", ";", ")", "»", '"')


def heading_of(text: str) -> tuple[int, str] | None:
    for level, pattern in _HEADINGS:
        match = pattern.match(text)
        if match:
            return level, match.group("label")
    return None


def _starts_structure(text: str) -> bool:
    return heading_of(text) is not None or _LIST_START.match(text) is not None


@dataclass
class _Draft:
    lines: list[Line] = field(default_factory=list)

    @property
    def last(self) -> Line:
        return self.lines[-1]


@dataclass
class _PageGeometry:
    left: float
    right: float


def _geometry(lines: list[Line]) -> dict[int, _PageGeometry]:
    result: dict[int, _PageGeometry] = {}
    for page in {ln.page for ln in lines}:
        text_lines = [ln for ln in lines if ln.page == page and not ln.is_table]
        if not text_lines:
            continue
        lefts = sorted(round(ln.bbox[0]) for ln in text_lines)
        # margen izquierdo = x0 más frecuente entre las líneas más a la izquierda
        left = float(max(set(lefts[: max(1, len(lefts) // 2)]), key=lefts.count))
        rights = sorted(ln.bbox[2] for ln in text_lines)
        # percentil 80: margen de justificación, robusto ante líneas que sobresalen
        result[page] = _PageGeometry(left=left, right=rights[int(0.8 * (len(rights) - 1))])
    return result


def _ends_paragraph(prev: Line, geo: _PageGeometry) -> bool:
    """En texto justificado, una línea corta solo aparece al final de párrafo o en títulos."""
    return prev.bbox[2] < geo.right - SHORT_LINE_RATIO * (geo.right - geo.left)


def _is_new_paragraph(prev: Line, line: Line, geo: dict[int, _PageGeometry]) -> bool:
    if prev.is_table or line.is_table:
        return True
    prev_geo = geo[prev.page]
    line_geo = geo[line.page]
    terminal = prev.text.endswith(_TERMINAL)
    if _ends_paragraph(prev, prev_geo):
        return True
    if terminal and _starts_structure(line.text):
        return True
    if line.page != prev.page:
        # Continuación entre páginas salvo sangría de primera línea.
        return terminal and line.bbox[0] > line_geo.left + INDENT_PT
    indented = line.bbox[0] > prev.bbox[0] + INDENT_PT and line.bbox[0] > line_geo.left + INDENT_PT
    # Sin puntuación final, la sangría suele ser francesa (títulos de artículo partidos).
    if indented and (terminal or _starts_structure(line.text)):
        return True
    height = max(prev.bbox[3] - prev.bbox[1], 1.0)
    if line.bbox[1] - prev.bbox[3] > GAP_RATIO * height:
        return True
    return abs(line.size - prev.size) > 0.6 or line.bold != prev.bold


def _join(lines: list[Line]) -> str:
    text = ""
    for line in lines:
        if not text:
            text = line.text
        elif text.endswith("-") and line.text[:1].islower():
            text = text[:-1] + line.text  # palabra partida con guion
        else:
            text = f"{text} {line.text}"
    return text


def segment(doc_id: str, lines: list[Line]) -> list[Paragraph]:
    """Agrupa líneas en párrafos y asigna anclas ``{doc_id}#p{página}-{orden}``."""
    geo = _geometry(lines)
    drafts: list[_Draft] = []
    for line in lines:
        if line.page not in geo and not line.is_table:
            continue
        if not drafts or _is_new_paragraph(drafts[-1].last, line, geo):
            drafts.append(_Draft())
        drafts[-1].lines.append(line)

    paragraphs: list[Paragraph] = []
    per_page: dict[int, int] = {}
    headings: dict[int, str] = {}
    offset = 0
    for draft in drafts:
        text = _join(draft.lines)
        page = draft.lines[0].page
        per_page[page] = per_page.get(page, 0) + 1
        found = None if draft.lines[0].is_table else heading_of(text)
        if found is not None:
            level, label = found
            headings = {k: v for k, v in headings.items() if k < level}
            headings[level] = label
        start = offset
        offset += len(text)
        paragraphs.append(
            Paragraph(
                anchor=f"{doc_id}#p{page}-{per_page[page]}",
                doc_id=doc_id,
                page=page,
                ord=per_page[page],
                heading_path=[headings[k] for k in sorted(headings)],
                text=text,
                char_start=start,
                char_end=offset,
                boxes=[Box(page=ln.page, bbox=ln.bbox) for ln in draft.lines],
                kind="tabla" if draft.lines[0].is_table else "texto",
            )
        )
        offset += len(PARAGRAPH_SEPARATOR)
    return paragraphs


def full_text(paragraphs: list[Paragraph]) -> str:
    """Texto completo en el que se miden ``char_start``/``char_end``."""
    return PARAGRAPH_SEPARATOR.join(p.text for p in paragraphs)
