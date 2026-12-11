"""Ingesta puntual: fetch → SHA-256/dedupe → extract → segment → guardar."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path

from boeclaro.agent.docid import doc_id_from_name
from boeclaro.agent.extract import extract
from boeclaro.agent.fetch import Fetcher, sha256_of
from boeclaro.agent.models import Document
from boeclaro.agent.segment import segment
from boeclaro.storage import LocalStore

log = logging.getLogger(__name__)


class IngestStatus(StrEnum):
    NUEVO = "nuevo"
    DUPLICADO = "duplicado"
    SIN_CAMBIOS = "sin cambios"


@dataclass(frozen=True)
class IngestResult:
    status: IngestStatus
    doc_id: str
    paragraphs: int


def process_pdf(
    data: bytes,
    *,
    name: str,
    url: str | None = None,
    source_id: str | None = None,
    fetched_at: datetime | None = None,
    etag: str | None = None,
    last_modified: str | None = None,
) -> Document:
    """Extrae y segmenta un PDF sin tocar el almacén."""
    sha = sha256_of(data)
    doc_id = doc_id_from_name(url or name, sha)
    extracted = extract(data)
    return Document(
        id=doc_id,
        source_id=source_id,
        url=url,
        sha256=sha,
        pages=extracted.pages,
        fetched_at=fetched_at or datetime.now(UTC),
        etag=etag,
        last_modified=last_modified,
        pages_without_text=extracted.pages_without_text,
        paragraphs=segment(doc_id, extracted.lines),
    )


def ingest_bytes(
    store: LocalStore,
    data: bytes,
    *,
    name: str,
    url: str | None = None,
    source_id: str | None = None,
    fetched_at: datetime | None = None,
    etag: str | None = None,
    last_modified: str | None = None,
) -> IngestResult:
    existing = store.find_by_sha256(sha256_of(data))
    if existing is not None:
        document = store.get(existing)
        return IngestResult(
            IngestStatus.DUPLICADO, existing, len(document.paragraphs) if document else 0
        )
    document = process_pdf(
        data,
        name=name,
        url=url,
        source_id=source_id,
        fetched_at=fetched_at,
        etag=etag,
        last_modified=last_modified,
    )
    if document.pages_without_text:
        log.warning("%s: páginas sin texto %s", document.id, document.pages_without_text)
    store.save(document, data)
    return IngestResult(IngestStatus.NUEVO, document.id, len(document.paragraphs))


def ingest_url(
    store: LocalStore, fetcher: Fetcher, url: str, source_id: str | None = None
) -> IngestResult:
    previous = store.find_by_url(url)
    fetched = fetcher.fetch(
        url,
        etag=previous.etag if previous else None,
        last_modified=previous.last_modified if previous else None,
    )
    if fetched is None:
        assert previous is not None  # solo hay 304 si se enviaron cabeceras condicionales
        return IngestResult(IngestStatus.SIN_CAMBIOS, previous.id, len(previous.paragraphs))
    return ingest_bytes(
        store,
        fetched.content,
        name=url,
        url=url,
        source_id=source_id,
        fetched_at=fetched.fetched_at,
        etag=fetched.etag,
        last_modified=fetched.last_modified,
    )


def ingest_file(store: LocalStore, path: Path, source_id: str | None = None) -> IngestResult:
    return ingest_bytes(store, path.read_bytes(), name=path.name, source_id=source_id)
