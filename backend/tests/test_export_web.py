"""Exportación del almacén para la web estática."""

from __future__ import annotations

import json
from pathlib import Path

from boeclaro.agent.ingest import ingest_file
from boeclaro.export_web import export, source_of
from boeclaro.storage import LocalStore

FIXTURES = Path(__file__).parent / "fixtures"


def test_exporta_indice_documento_e_imagenes(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "store")
    ingest_file(store, FIXTURES / "BOE-A-2026-26020.pdf")
    out = tmp_path / "data"

    index = export(store, out)

    assert [e["id"] for e in index] == ["BOE-A-2026-26020"]
    assert index[0]["title"].startswith("Orden ECM/1352/2026")
    assert index[0]["summary"] is None
    detail = json.loads((out / "docs" / "BOE-A-2026-26020.json").read_text(encoding="utf-8"))
    assert len(detail["page_sizes"]) == 4
    assert detail["page_sizes"][0] == {"n": 1, "width": 595.28, "height": 841.89}
    first = detail["paragraphs"][0]
    assert first["anchor"] == "BOE-A-2026-26020#p1-1" and first["boxes"]
    assert {"kind": "importe", "valor": "2 euro"}.items() <= detail["ficha"][0].items()
    assert all(d["anchor"].startswith("BOE-A-2026-26020#") for d in detail["ficha"])
    images = sorted(p.name for p in (out / "pages" / "BOE-A-2026-26020").iterdir())
    assert images == ["1.jpg", "2.jpg", "3.jpg", "4.jpg"]
    assert (out / "pages" / "BOE-A-2026-26020" / "1.jpg").read_bytes()[:2] == b"\xff\xd8"


def test_reexportar_limpia_lo_anterior(tmp_path: Path) -> None:
    out = tmp_path / "data"
    stale = out / "docs" / "VIEJO.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}", encoding="utf-8")

    assert export(LocalStore(tmp_path / "vacio"), out) == []
    assert not stale.exists()
    assert json.loads((out / "index.json").read_text(encoding="utf-8")) == []


def test_fuente_por_identificador() -> None:
    assert source_of("BOE-A-2026-1") == "BOE"
    assert source_of("BOJA26-238-00005") == "BOJA"
    assert source_of("DOC-abc") == "Otro"
