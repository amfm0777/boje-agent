"""Exporta el almacén a JSON + imágenes de página para la web estática.

Genera en ``out``: ``index.json``, ``docs/<id>.json``, ``oposiciones/<id>.json``,
``material/<clave>.json`` y ``pages/<id>/<n>.jpg``.
La web (Next.js en exportación estática) lee estos ficheros al compilar.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pymupdf

from boeclaro.agent.ficha import extract_ficha
from boeclaro.agent.material import load_material
from boeclaro.agent.models import document_title
from boeclaro.agent.normas import TablaNormas, fuentes, load_tabla
from boeclaro.agent.oposicion import Oposicion
from boeclaro.agent.temario import Tema
from boeclaro.storage import LocalStore

PAGE_SCALE = 1.25
JPEG_QUALITY = 60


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


def _oposicion_entry(op: Oposicion) -> dict[str, Any]:
    fin = next((h for h in op.hitos if h.tipo == "solicitud" and h.fecha), None)
    return {
        "denominacion": op.datos.denominacion.valor,
        "plazas": sum(p.numero for p in op.datos.plazas if p.turno != "discapacidad"),
        "fin_solicitud": fin.fecha.isoformat() if fin and fin.fecha else None,
        "fin_estimado": bool(fin and fin.estado == "estimado"),
    }


def _export_temas(
    op: Oposicion, tabla: TablaNormas, data_dir: Path, out: Path
) -> list[dict[str, Any]]:
    """Temas con sus fuentes; copia a la web el material de los que lo tienen."""
    (out / "material").mkdir(parents=True, exist_ok=True)
    temas = []
    for tema in op.temas:
        fts = fuentes(tema.texto, tabla)
        material = load_material(data_dir, fts)
        if material:
            (out / "material" / f"{material.clave}.json").write_text(
                material.model_dump_json(exclude={"descartes"}), encoding="utf-8"
            )
        temas.append(
            {
                **tema.model_dump(mode="json"),
                "codigo": tema.codigo,
                "enlaces": [e.model_dump(mode="json") for e in fts.enlaces],
                "material": material.clave if material else None,
                "previsto": bool(fts.con_texto),
            }
        )
    return temas


def load_publicada(path: Path) -> Oposicion:
    """Oposición a partir del JSON de la web, para trabajar sin el almacén local."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    campos = Tema.model_fields
    raw["temas"] = [{k: v for k, v in t.items() if k in campos} for t in raw["temas"]]
    return Oposicion.model_validate({**raw, "descartes": []})


def actualizar_material(out: Path, data_dir: Path) -> int:
    """Pone en la web el material nuevo sin el almacén; devuelve los temas con material."""
    tabla = load_tabla(data_dir)
    total = 0
    for path in sorted((out / "oposiciones").glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["temas"] = _export_temas(load_publicada(path), tabla, data_dir, out)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        total += sum(t["material"] is not None for t in payload["temas"])
    return total


def _export_oposicion(
    op: Oposicion, entry: dict[str, Any], tabla: TablaNormas, data_dir: Path, out: Path
) -> None:
    """Datos de la oposición, con las fuentes y el material de cada tema."""
    payload = {
        **op.model_dump(mode="json", exclude={"descartes", "temas"}),
        "source": entry["source"],
        "title": entry["title"],
        "url": entry["url"],
        "temas": _export_temas(op, tabla, data_dir, out),
    }
    (out / "oposiciones" / f"{op.doc_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def export(store: LocalStore, out: Path, data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Exporta todos los documentos del almacén y devuelve el índice."""
    for sub in ("docs", "pages", "oposiciones", "material"):
        shutil.rmtree(out / sub, ignore_errors=True)
    for sub in ("docs", "oposiciones", "material"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    tabla = load_tabla(data_dir) if data_dir else TablaNormas()

    index: list[dict[str, Any]] = []
    for doc_id in store.document_ids():
        document = store.get(doc_id)
        if document is None:
            continue
        pdf = store.pdf_path(document.sha256).read_bytes()
        summary = store.get_summary(doc_id)
        op = store.get_oposicion(doc_id)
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
            "oposicion": _oposicion_entry(op) if op else None,
        }
        if op:
            _export_oposicion(op, entry, tabla, data_dir or Path("data"), out)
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
