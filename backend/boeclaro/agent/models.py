"""Modelos de datos de la tubería de ingesta."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

BBox = tuple[float, float, float, float]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Line(Frozen):
    """Línea de texto del PDF ya limpia de cabeceras y pies."""

    page: int = Field(ge=1)
    text: str
    bbox: BBox
    size: float
    font: str
    bold: bool = False
    is_table: bool = False


class Box(Frozen):
    page: int = Field(ge=1)
    bbox: BBox


class Paragraph(Frozen):
    """Párrafo lógico con ancla estable: ``{doc_id}#p{página}-{orden}``."""

    anchor: str
    doc_id: str
    page: int = Field(ge=1)
    ord: int = Field(ge=1)
    heading_path: list[str]
    text: str
    char_start: int = Field(ge=0)
    char_end: int = Field(ge=0)
    boxes: list[Box]
    kind: str = "texto"


class ExtractedPdf(Frozen):
    pages: int
    lines: list[Line]
    pages_without_text: list[int]


class Document(Frozen):
    """Documento procesado tal como se guarda en el almacén."""

    id: str
    source_id: str | None
    url: str | None
    sha256: str
    pages: int
    fetched_at: datetime
    etag: str | None = None
    last_modified: str | None = None
    pages_without_text: list[int] = Field(default_factory=list)
    paragraphs: list[Paragraph]


def document_title(document: Document) -> str:
    """Primer párrafo largo del encabezado: suele ser el título oficial."""
    for para in document.paragraphs[:10]:
        if len(para.text) > 60 and not para.text.isupper():
            return para.text
    return document.id
