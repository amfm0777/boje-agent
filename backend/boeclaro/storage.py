"""Almacén local de PDFs originales y documentos procesados.

Provisional hasta M4, cuando los documentos pasen a PostgreSQL:
``pdfs/<sha[:2]>/<sha>.pdf``, ``documents/<doc_id>.json``, ``summaries/<doc_id>.json``
e ``index.json``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from pydantic import BaseModel, Field

from boeclaro.agent.models import Document
from boeclaro.agent.oposicion import Oposicion
from boeclaro.agent.summary_models import StoredSummary


class _Index(BaseModel):
    by_sha256: dict[str, str] = Field(default_factory=dict)
    by_url: dict[str, str] = Field(default_factory=dict)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


class LocalStore:
    def __init__(self, root: Path) -> None:
        self.root = root
        self._index_path = root / "index.json"
        self._index = (
            _Index.model_validate_json(self._index_path.read_bytes())
            if self._index_path.exists()
            else _Index()
        )

    def pdf_path(self, sha256: str) -> Path:
        return self.root / "pdfs" / sha256[:2] / f"{sha256}.pdf"

    def _doc_path(self, doc_id: str) -> Path:
        return self.root / "documents" / f"{doc_id}.json"

    def find_by_sha256(self, sha256: str) -> str | None:
        return self._index.by_sha256.get(sha256)

    def find_by_url(self, url: str) -> Document | None:
        doc_id = self._index.by_url.get(url)
        return self.get(doc_id) if doc_id else None

    def get(self, doc_id: str) -> Document | None:
        path = self._doc_path(doc_id)
        if not path.exists():
            return None
        return Document.model_validate_json(path.read_bytes())

    def save(self, document: Document, pdf: bytes) -> None:
        pdf_path = self.pdf_path(document.sha256)
        if not pdf_path.exists():
            _write_atomic(pdf_path, pdf)
        _write_atomic(
            self._doc_path(document.id),
            document.model_dump_json(indent=2).encode("utf-8"),
        )
        self._index.by_sha256[document.sha256] = document.id
        if document.url:
            self._index.by_url[document.url] = document.id
        _write_atomic(
            self._index_path,
            json.dumps(self._index.model_dump(), indent=2, sort_keys=True).encode("utf-8"),
        )

    def document_ids(self) -> list[str]:
        return sorted(set(self._index.by_sha256.values()))

    def _summary_path(self, doc_id: str) -> Path:
        return self.root / "summaries" / f"{doc_id}.json"

    def save_summary(self, summary: StoredSummary) -> None:
        _write_atomic(
            self._summary_path(summary.doc_id),
            summary.model_dump_json(indent=2).encode("utf-8"),
        )

    def get_summary(self, doc_id: str) -> StoredSummary | None:
        path = self._summary_path(doc_id)
        if not path.exists():
            return None
        return StoredSummary.model_validate_json(path.read_bytes())

    def _oposicion_path(self, doc_id: str) -> Path:
        return self.root / "oposiciones" / f"{doc_id}.json"

    def save_oposicion(self, oposicion: Oposicion) -> None:
        _write_atomic(
            self._oposicion_path(oposicion.doc_id),
            oposicion.model_dump_json(indent=2).encode("utf-8"),
        )

    def get_oposicion(self, doc_id: str) -> Oposicion | None:
        path = self._oposicion_path(doc_id)
        if not path.exists():
            return None
        return Oposicion.model_validate_json(path.read_bytes())
