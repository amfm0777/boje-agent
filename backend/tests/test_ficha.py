"""Ficha extractiva sin IA: reglas de plazos, importes, fechas y entrada en vigor."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from boeclaro.agent.ficha import Dato, extract_ficha
from boeclaro.agent.ingest import process_pdf
from boeclaro.agent.models import Document, Paragraph

FIXTURES = Path(__file__).parent / "fixtures"


def doc(*texts: str) -> Document:
    paragraphs = [
        Paragraph(
            anchor=f"X#p1-{i}",
            doc_id="X",
            page=1,
            ord=i,
            heading_path=[],
            text=text,
            char_start=0,
            char_end=len(text),
            boxes=[],
        )
        for i, text in enumerate(texts, start=1)
    ]
    return Document(
        id="X",
        source_id=None,
        url=None,
        sha256="0" * 64,
        pages=1,
        fetched_at=datetime(2026, 12, 13, tzinfo=UTC),
        paragraphs=paragraphs,
    )


def pares(datos: list[Dato]) -> list[tuple[str, str]]:
    return [(d.kind, d.valor) for d in datos]


def test_plazo_con_duracion_en_letra_y_cifra() -> None:
    ficha = extract_ficha(
        doc(
            "El plazo de presentación de solicitudes será de diez días hábiles a contar desde "
            "el siguiente al de la publicación.",
            "Plazo: 30 días.",
            "Las personas aspirantes dispondrán de un plazo de quince (15) días naturales.",
        )
    )
    assert pares(ficha) == [
        ("plazo", "diez días hábiles"),
        ("plazo", "30 días"),
        ("plazo", "quince (15) días naturales"),
    ]
    assert ficha[0].anchor == "X#p1-1"
    assert ficha[0].contexto.startswith("El plazo de presentación")


def test_duracion_sin_la_palabra_plazo_no_cuenta() -> None:
    assert extract_ficha(doc("El curso dura dos meses y tiene tres módulos.")) == []


def test_plazos_de_recurso_aparte() -> None:
    ficha = extract_ficha(
        doc(
            "Contra la presente resolución podrá interponerse recurso potestativo de "
            "reposición en el plazo de un mes."
        )
    )
    assert pares(ficha) == [("recurso", "un mes")]


def test_plazo_que_termina_en_fecha() -> None:
    ficha = extract_ficha(
        doc("El plazo de presentación de candidaturas será hasta el 22 de enero de 2027.")
    )
    assert pares(ficha) == [("plazo", "22 de enero de 2027")]


def test_importes_sin_repetir() -> None:
    ficha = extract_ficha(
        doc(
            "La tasa será de 31,10 euros; el importe reducido, de 15,55 euros.",
            "Para familias numerosas, 15,55 euros. Presupuesto total: 1.250.000 €.",
            "Monedas en euros destinadas a la circulación.",
        )
    )
    assert pares(ficha) == [
        ("importe", "31,10 euros"),
        ("importe", "15,55 euros"),
        ("importe", "1.250.000 €"),
    ]


def test_fechas_recientes_sin_las_de_normas_citadas() -> None:
    ficha = extract_ficha(
        doc(
            "De acuerdo con la Ley 39/2015, de 1 de octubre de 2015, del Procedimiento.",
            "En sesión de 2 de octubre de 2026 se aprobó la delegación.",
            "Reglamento (UE) 1/2026, de 3 de marzo de 2026, sobre monedas.",
            "Málaga, 2 de octubre de 2026.",
        )
    )
    assert pares(ficha) == [("fecha", "2 de octubre de 2026")]


def test_entrada_en_vigor() -> None:
    ficha = extract_ficha(
        doc("Las presentes bases entrarán en vigor el día siguiente al de su publicación.")
    )
    assert pares(ficha) == [("vigor", "Entrada en vigor")]


def test_limite_por_tipo() -> None:
    texts = [f"El plazo {i} será de {i} días hábiles." for i in range(1, 20)]
    assert len(extract_ficha(doc(*texts), max_per_kind=5)) == 5


def test_pdf_real_de_bases_del_boja() -> None:
    name = "BOJA26-238-00005-16295-01_00347520.pdf"
    document = process_pdf((FIXTURES / name).read_bytes(), name=name)
    ficha = extract_ficha(document)
    kinds = {d.kind for d in ficha}
    assert {"plazo", "vigor", "recurso"} <= kinds
    assert ("plazo", "seis meses") in pares(ficha)
    anchors = {p.anchor for p in document.paragraphs}
    texts = {p.anchor: p.text for p in document.paragraphs}
    for dato in ficha:
        assert dato.anchor in anchors
        assert dato.valor in texts[dato.anchor] or dato.kind == "vigor"
