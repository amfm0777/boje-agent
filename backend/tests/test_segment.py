"""Criterios de aceptación de M1 sobre PDFs reales de BOE y BOJA."""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

import pytest

from boeclaro.agent.docid import doc_id_from_name
from boeclaro.agent.ingest import process_pdf
from boeclaro.agent.models import Document
from boeclaro.agent.segment import full_text, heading_of

FIXTURES = Path(__file__).parent / "fixtures"
PDFS = sorted(FIXTURES.glob("*.pdf"))
BOILERPLATE = re.compile(
    r"BOLET[IÍ]N OFICIAL DEL ESTADO|Verificable en|cve: BOE|Dep[oó]sito Legal|"
    r"Andalucía BOJA|Número \d+ - \w+, \d+ de|p[aá]gina \d+/\d+|ISSN|Pág\. \d+"
)


@cache
def processed(name: str) -> Document:
    path = FIXTURES / name
    return process_pdf(path.read_bytes(), name=name)


def test_hay_dos_fixtures_de_cada_boletin() -> None:
    names = [p.name for p in PDFS]
    assert sum(n.startswith("BOE-") for n in names) >= 2
    assert sum(n.startswith("BOJA") for n in names) >= 2


@pytest.mark.parametrize("pdf", PDFS, ids=lambda p: p.name[:16])
def test_anclas_unicas_y_con_formato(pdf: Path) -> None:
    doc = processed(pdf.name)
    anchors = [p.anchor for p in doc.paragraphs]

    assert len(doc.paragraphs) > 5
    assert len(anchors) == len(set(anchors))
    for para in doc.paragraphs:
        assert para.anchor == f"{doc.id}#p{para.page}-{para.ord}"
        assert para.boxes and para.boxes[0].page == para.page


@pytest.mark.parametrize("pdf", PDFS, ids=lambda p: p.name[:16])
def test_anclas_estables_entre_ejecuciones(pdf: Path) -> None:
    first = process_pdf(pdf.read_bytes(), name=pdf.name)
    second = process_pdf(pdf.read_bytes(), name=pdf.name)

    assert [p.model_dump() for p in first.paragraphs] == [p.model_dump() for p in second.paragraphs]


@pytest.mark.parametrize("pdf", PDFS, ids=lambda p: p.name[:16])
def test_sin_cabeceras_ni_pies(pdf: Path) -> None:
    doc = processed(pdf.name)

    leaked = [p.anchor for p in doc.paragraphs if BOILERPLATE.search(p.text)]
    assert leaked == []


@pytest.mark.parametrize("pdf", PDFS, ids=lambda p: p.name[:16])
def test_articulo_siempre_inicia_parrafo(pdf: Path) -> None:
    doc = processed(pdf.name)
    inside = re.compile(r"(?<=[.:;]) Artículo \d+\. [A-ZÁÉÍÓÚ]")

    assert [p.anchor for p in doc.paragraphs if inside.search(p.text)] == []


def test_articulos_del_boe_son_parrafos_y_encabezados() -> None:
    doc = processed("BOE-A-2026-26020.pdf")
    articles = [p for p in doc.paragraphs if re.match(r"Artículo \d+\.", p.text)]

    assert [p.text.split(".")[0] for p in articles] == [f"Artículo {n}" for n in range(1, 8)]
    body = doc.paragraphs[doc.paragraphs.index(articles[2]) + 1]
    assert body.heading_path == ["Artículo 3"]


def test_titulo_de_articulo_en_dos_lineas_no_se_parte() -> None:
    doc = processed("BOE-A-2026-26020.pdf")
    article = next(p for p in doc.paragraphs if p.text.startswith("Artículo 6."))

    assert "Banco de España" in article.text
    assert len(article.boxes) == 4  # título de 4 líneas con sangría francesa
    assert {b.page for b in article.boxes} == {3}


def test_parrafo_que_cruza_de_pagina() -> None:
    doc = processed("BOE-A-2026-26020.pdf")

    crossing = [p for p in doc.paragraphs if len({b.page for b in p.boxes}) > 1]
    assert crossing
    assert all(p.page == p.boxes[0].page for p in crossing)


def test_tablas_como_parrafos() -> None:
    doc = processed("BOE-A-2026-26057.pdf")
    tables = [p for p in doc.paragraphs if p.kind == "tabla"]

    assert len(tables) == 4
    assert all(p.page == 2 for p in tables)
    assert tables[0].text.startswith("Acceso general | Discapacidad | Total")


def test_bases_del_boja_en_heading_path() -> None:
    doc = processed("BOJA26-238-00014-16183-01_00347409.pdf")
    disp = next(p for p in doc.paragraphs if p.text.startswith("D I S P O N G O"))
    items = [p for p in doc.paragraphs if p.heading_path == ["Base primera"]]

    assert disp.text == "D I S P O N G O"
    assert "12. Cooperación internacional para el desarrollo." in [p.text for p in items]


def test_documento_de_una_pagina() -> None:
    """Con una sola página no hay repeticiones: la cabecera se quita por sus fórmulas fijas."""
    doc = processed("BOE-A-2026-26040.pdf")
    texts = [p.text for p in doc.paragraphs]

    assert doc.pages == 1
    assert texts[0] == "II. AUTORIDADES Y PERSONAL"
    assert texts[4].startswith("Real Decreto 1095/2026") and texts[4].endswith("Germán.")
    assert len(texts) == 11


def test_offsets_apuntan_al_texto_completo() -> None:
    doc = processed("BOJA26-238-00005-16295-01_00347520.pdf")
    text = full_text(doc.paragraphs)

    for para in doc.paragraphs:
        assert text[para.char_start : para.char_end] == para.text


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-26020.pdf", "BOE-A-2026-26020"),
        ("BOJA26-238-00014-16183-01_00347409.pdf", "BOJA26-238-00014-16183"),
        # Mismo boletín y mismas páginas, otra disposición: el id no debe coincidir.
        (
            "https://www.juntadeandalucia.es/boja/2026/238/BOJA26-238-00013-16272-01_00347499.pdf",
            "BOJA26-238-00013-16272",
        ),
        (
            "https://www.juntadeandalucia.es/boja/2026/238/BOJA26-238-00013-16270-01_00347495.pdf",
            "BOJA26-238-00013-16270",
        ),
        ("https://example.org/otro.pdf", "DOC-abcdef0123456789"),
    ],
)
def test_doc_id(name: str, expected: str) -> None:
    assert doc_id_from_name(name, "abcdef0123456789ffff") == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Artículo 12. Plazos.", (3, "Artículo 12")),
        ("CAPÍTULO II", (1, "CAPÍTULO II")),
        ("Disposición final primera. Entrada en vigor.", (3, "Disposición final primera")),
        ("El artículo 4 del Reglamento", None),
        ("Duodécima. Condiciones de pago.", (3, "Duodécima")),
        ("Decimotercera. Régimen general.", (3, "Decimotercera")),
        ("Decimoctava. Recursos.", (3, "Decimoctava")),
        ("Vigésima primera. Final.", (3, "Vigésima primera")),
        ("Décimo. Otro.", (3, "Décimo")),
    ],
)
def test_heading_of(text: str, expected: tuple[int, str] | None) -> None:
    assert heading_of(text) == expected
