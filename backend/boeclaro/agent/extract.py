"""Extracción de líneas con posición desde un PDF (PyMuPDF + OCR opcional)."""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import pymupdf

from boeclaro.agent.models import BBox, ExtractedPdf, Line

log = logging.getLogger(__name__)

# Zonas de margen (fracción de página) donde se buscan cabeceras y pies.
TOP_BAND = 0.13
BOTTOM_BAND = 0.90
SIDE_BAND = 0.10
MIN_TABLE_DRAWINGS = 4  # trazos en el cuerpo necesarios para buscar tablas

_SPACES = re.compile(r"[\s  -​ ]+")
_BOILERPLATE = re.compile(
    r"^(bolet[ií]n oficial|n[úu]m(ero)?\.? \d+|cve:|verificable en|dep[óo]sito legal|"
    r"p[áa]gina \d+|issn|d\. ?l\.:|boja$|https?://|sec\. [ivx]+|p[áa]g\. \d+|"
    r"(lunes|martes|mi[ée]rcoles|jueves|viernes|s[áa]bado|domingo),? \d{1,2} de )",
    re.IGNORECASE,
)


def clean_text(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def _repeat_key(text: str) -> str:
    return re.sub(r"\d+", "#", text.lower())


def _in_margin(bbox: BBox, width: float, height: float) -> bool:
    x0, y0, x1, y1 = bbox
    return (
        y1 < TOP_BAND * height
        or y0 > BOTTOM_BAND * height
        or x0 > (1 - SIDE_BAND) * width
        or x1 < SIDE_BAND * width
    )


def _inside(bbox: BBox, area: BBox) -> bool:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    return area[0] <= cx <= area[2] and area[1] <= cy <= area[3]


def _as_bbox(value: Any) -> BBox:
    x0, y0, x1, y1 = (round(float(v), 2) for v in value)
    return (x0, y0, x1, y1)


def _table_text(rows: list[list[str | None]]) -> str:
    cleaned = [" | ".join(clean_text(cell or "") for cell in row) for row in rows]
    return "; ".join(row for row in cleaned if row.strip(" |"))


def _page_lines(page: pymupdf.Page) -> tuple[list[Line], list[Line]]:
    """Devuelve (líneas normales, líneas en zona de margen) de una página."""
    number = page.number + 1 if page.number is not None else 1
    width, height = page.rect.width, page.rect.height
    # find_tables solo detecta tablas con filetes y es lento: se busca únicamente en el
    # cuerpo de la página y solo si allí hay trazos vectoriales (no el marco de cabecera).
    body_area = pymupdf.Rect(0, TOP_BAND * height, width, BOTTOM_BAND * height)
    strokes = sum(1 for d in page.get_drawings() if d["rect"].intersects(body_area))
    tables = (
        [
            t
            for t in page.find_tables(clip=body_area).tables
            if t.row_count >= 2 and t.col_count >= 2
        ]
        if strokes >= MIN_TABLE_DRAWINGS
        else []
    )
    table_boxes = [_as_bbox(t.bbox) for t in tables]
    body: list[Line] = []
    margin: list[Line] = []

    data: dict[str, Any] = page.get_text("dict")
    for block in data["blocks"]:
        if block.get("type") != 0:
            continue
        for raw in block["lines"]:
            dx, dy = raw["dir"]
            if abs(dy) > 0.01 or dx < 0.99:  # texto vertical: códigos de verificación
                continue
            spans = [s for s in raw["spans"] if s["text"].strip()]
            text = clean_text("".join(s["text"] for s in raw["spans"]))
            if not text or not spans:
                continue
            bbox = _as_bbox(raw["bbox"])
            if any(_inside(bbox, area) for area in table_boxes):
                continue
            font = str(spans[0]["font"])
            line = Line(
                page=number,
                text=text,
                bbox=bbox,
                size=round(max(float(s["size"]) for s in spans), 1),
                font=font,
                bold="bold" in font.lower() or bool(int(spans[0]["flags"]) & 16),
            )
            (margin if _in_margin(bbox, width, height) else body).append(line)

    for table, area in zip(tables, table_boxes, strict=True):
        text = _table_text(table.extract())
        if text:
            body.append(
                Line(page=number, text=text, bbox=area, size=0, font="tabla", is_table=True)
            )
    return body, margin


def extract_lines(data: bytes) -> ExtractedPdf:
    """Extrae las líneas en orden de lectura, sin cabeceras, pies ni texto vertical."""
    with pymupdf.Document(stream=data, filetype="pdf") as doc:
        pages = doc.page_count
        per_page = [_page_lines(page) for page in doc]
        without_text = [i + 1 for i, page in enumerate(doc) if not page.get_text().strip()]

    counts: Counter[str] = Counter()
    for _, margin in per_page:
        counts.update({_repeat_key(line.text) for line in margin})
    threshold = max(2, pages // 2)

    lines: list[Line] = []
    for body, margin in per_page:
        kept = [
            line
            for line in margin
            if not _BOILERPLATE.match(line.text) and counts[_repeat_key(line.text)] < threshold
        ]
        page_lines = body + kept
        page_lines.sort(key=lambda ln: (round(ln.bbox[1]), ln.bbox[0]))
        lines.extend(page_lines)
    return ExtractedPdf(pages=pages, lines=lines, pages_without_text=without_text)


def ocr_pdf(data: bytes) -> bytes | None:
    """Añade capa de texto con ocrmypdf (Tesseract ``spa``) si está instalado."""
    if shutil.which("ocrmypdf") is None:
        log.warning("Hay páginas sin texto y ocrmypdf no está instalado; se omite el OCR")
        return None
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.pdf"), Path(tmp, "out.pdf")
        src.write_bytes(data)
        result = subprocess.run(
            ["ocrmypdf", "--skip-text", "-l", "spa", "--quiet", str(src), str(dst)],
            check=False,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            log.error("ocrmypdf falló: %s", result.stderr.strip())
            return None
        return dst.read_bytes()


def extract(data: bytes) -> ExtractedPdf:
    """Extrae el PDF y, si hay páginas sin capa de texto, intenta OCR."""
    result = extract_lines(data)
    if result.pages_without_text:
        ocr = ocr_pdf(data)
        if ocr is not None:
            with_ocr = extract_lines(ocr)
            return with_ocr
    return result
