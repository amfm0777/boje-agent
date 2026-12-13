"""Exporta el almacén a JSON + imágenes de página para la web estática.

Genera en ``out``: ``index.json``, ``docs/<id>.json`` y ``pages/<id>/<n>.jpg``.
La web (Next.js en exportación estática) lee estos ficheros al compilar.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pymupdf

from boeclaro.agent.ficha import extract_ficha
from boeclaro.agent.models import Document
from boeclaro.storage import LocalStore

PAGE_SCALE = 1.25
JPEG_QUALITY = 60


def document_title(document: Document) -> str:
    """Primer párrafo largo del encabezado: suele ser el título oficial."""
    for para in document.paragraphs[:10]:
        if len(para.text) > 60 and not para.text.isupper():
            return para.text
    return document.id


def source_of(doc_id: str) -> str:
    if doc_id.startswith("BOE-"):
        return "BOE"
    if doc_id.startswith("BOJA"):
        return "BOJA"
    return "Otro"


def _render_pages(pdf: bytes, target: Path) -> list[dict[str, Any]]:
    target.mkdir(parents=True, exist_ok=True)
    pages: list[dict[str, Any]] = []
    with pymupdf.Document(stream=pdf, filetype="pdf") as doc:
        for page in doc:
            number = (page.number or 0) + 1
            pix = page.get_pixmap(matrix=pymupdf.Matrix(PAGE_SCALE, PAGE_SCALE))
            (target / f"{number}.jpg").write_bytes(
                pix.tobytes(output="jpeg", jpg_quality=JPEG_QUALITY)
            )
            pages.append(
                {
                    "n": number,
                    "width": round(page.rect.width, 2),
                    "height": round(page.rect.height, 2),
                }
            )
    return pages


def export(store: LocalStore, out: Path) -> list[dict[str, Any]]:
    """Exporta todos los documentos del almacén y devuelve el índice."""
    for sub in ("docs", "pages"):
        shutil.rmtree(out / sub, ignore_errors=True)
    (out / "docs").mkdir(parents=True, exist_ok=True)

    index: list[dict[str, Any]] = []
    for doc_id in store.document_ids():
        document = store.get(doc_id)
        if document is None:
            continue
        pdf = store.pdf_path(document.sha256).read_bytes()
        summary = store.get_summary(doc_id)
        entry: dict[str, Any] = {
            "id": doc_id,
            "source": source_of(doc_id),
            "title": document_title(document),
            "url": document.url,
            "pages": document.pages,
            "paragraphs": len(document.paragraphs),
            "summary": (
                {
                    "titulo_llano": summary.resumen.titulo_llano,
                    "en_una_frase": summary.resumen.en_una_frase,
                    "tipo": summary.resumen.tipo,
                    "a_quien_afecta": summary.resumen.a_quien_afecta,
                }
                if summary
                else None
            ),
        }
        detail = {
            **entry,
            "page_sizes": _render_pages(pdf, out / "pages" / doc_id),
            "fetched_at": document.fetched_at.isoformat(),
            "paragraphs": [p.model_dump(mode="json") for p in document.paragraphs],
            "summary": summary.model_dump(mode="json") if summary else None,
            "ficha": [d.model_dump(mode="json") for d in extract_ficha(document)],
        }
        (out / "docs" / f"{doc_id}.json").write_text(
            json.dumps(detail, ensure_ascii=False), encoding="utf-8"
        )
        index.append(entry)

    index.sort(key=lambda e: (e["source"], e["id"]))
    (out / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return index
