"""Descarga (con transporte simulado), deduplicación y CLI de ingesta."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
import pytest
from typer.testing import CliRunner

from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.agent.ingest import IngestStatus, ingest_file, ingest_url
from boeclaro.cli import app
from boeclaro.config import CrawlerConfig
from boeclaro.storage import LocalStore

FIXTURES = Path(__file__).parent / "fixtures"
PDF = (FIXTURES / "BOE-A-2026-26020.pdf").read_bytes()
URL = "https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-26020.pdf"
ROBOTS = "User-agent: *\nDisallow: /privado/\n"

Handler = Callable[[httpx.Request], httpx.Response]


def make_fetcher(handler: Handler, **overrides: object) -> tuple[Fetcher, list[float]]:
    sleeps: list[float] = []
    config = CrawlerConfig.model_validate({"retries": 2, **overrides})
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Fetcher(config, client=client, sleep=sleeps.append), sleeps


def site(pdf: bytes = PDF, etag: str = '"v1"') -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=ROBOTS)
        if request.headers.get("If-None-Match") == etag:
            return httpx.Response(304)
        return httpx.Response(200, content=pdf, headers={"ETag": etag})

    return handler


def test_descarga_pdf_con_sha256() -> None:
    fetcher, _ = make_fetcher(site())
    result = fetcher.fetch(URL)

    assert result is not None
    assert result.content == PDF
    assert len(result.sha256) == 64
    assert result.etag == '"v1"'


def test_respeta_robots_txt() -> None:
    fetcher, _ = make_fetcher(site())

    with pytest.raises(FetchError, match="robots.txt"):
        fetcher.fetch("https://www.boe.es/privado/doc.pdf")


def test_rechaza_lo_que_no_es_pdf() -> None:
    fetcher, _ = make_fetcher(site(pdf=b"<html>no</html>"))

    with pytest.raises(FetchError, match="no es un PDF"):
        fetcher.fetch(URL)


def test_rechaza_pdf_demasiado_grande() -> None:
    fetcher, _ = make_fetcher(site(pdf=b"%PDF-" + b"0" * (1024 * 1024 + 1)), max_pdf_mb=1)

    with pytest.raises(FetchError, match="max_pdf_mb"):
        fetcher.fetch(URL)


def test_reintenta_errores_503() -> None:
    calls = {"pdf": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["pdf"] += 1
        if calls["pdf"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=PDF)

    fetcher, sleeps = make_fetcher(handler)

    assert fetcher.fetch(URL) is not None
    assert calls["pdf"] == 3
    assert 2.0 in sleeps and 4.0 in sleeps  # backoff exponencial


def test_limite_de_velocidad_por_dominio() -> None:
    fetcher, sleeps = make_fetcher(site(), rate_limit_rps=0.5)
    fetcher.fetch(URL)
    fetcher.fetch(URL)

    assert sleeps and max(sleeps) > 1.5


def test_ingesta_deduplica_y_usa_etag(tmp_path: Path) -> None:
    store = LocalStore(tmp_path)
    fetcher, _ = make_fetcher(site())

    first = ingest_url(store, fetcher, URL, source_id="boe")
    again = ingest_url(store, fetcher, URL, source_id="boe")
    same_file = ingest_file(LocalStore(tmp_path), FIXTURES / "BOE-A-2026-26020.pdf")

    assert first.status is IngestStatus.NUEVO and first.doc_id == "BOE-A-2026-26020"
    assert again.status is IngestStatus.SIN_CAMBIOS
    assert same_file.status is IngestStatus.DUPLICADO
    stored = LocalStore(tmp_path).get("BOE-A-2026-26020")
    assert stored is not None and stored.url == URL and stored.source_id == "boe"
    assert LocalStore(tmp_path).pdf_path(stored.sha256).read_bytes() == PDF


def test_cli_ingest_file(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    store = (tmp_path / "store").as_posix()
    config.write_text(
        "sources:\n  - {id: boe, name: BOE, mode: root, root: 'https://www.boe.es/'}\n"
        f"storage:\n  path: '{store}'\n",
        encoding="utf-8",
    )
    pdf = FIXTURES / "BOJA26-238-00005-16295-01_00347520.pdf"
    runner = CliRunner()

    first = runner.invoke(app, ["ingest", "--file", str(pdf), "--config", str(config)])
    second = runner.invoke(app, ["ingest", "--file", str(pdf), "--config", str(config)])

    assert first.exit_code == 0, first.output
    assert "BOJA26-238-00005-16295: nuevo" in first.output
    assert "duplicado" in second.output


def test_cli_rechaza_fuente_de_rastreo(tmp_path: Path) -> None:
    config = tmp_path / "config.yaml"
    config.write_text(
        "sources:\n  - {id: boe, name: BOE, mode: root, root: 'https://www.boe.es/'}\n",
        encoding="utf-8",
    )
    result = CliRunner().invoke(app, ["ingest", "--source", "boe", "--config", str(config)])

    assert result.exit_code != 0
    assert "crawl" in result.output
