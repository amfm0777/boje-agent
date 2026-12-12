"""M3: descubrimiento (sumario del BOE, boletín del BOJA, rastreo BFS) con un sitio simulado."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from boeclaro import cli
from boeclaro.agent.discover.boe_api import discover_boe, parse_sumario, sumario_url
from boeclaro.agent.discover.boja import bulletin_urls, discover_boja, is_disposition_pdf
from boeclaro.agent.discover.links import extract_links
from boeclaro.agent.discover.root_crawler import FrontierStore, RootCrawler
from boeclaro.agent.fetch import Fetcher
from boeclaro.config import AppConfig, CrawlConfig, CrawlerConfig, SourceConfig

FIXTURES = Path(__file__).parent / "fixtures"
PDF = (FIXTURES / "BOE-A-2026-26020.pdf").read_bytes()
HTML = "text/html; charset=utf-8"

Handler = Callable[[httpx.Request], httpx.Response]


class FakeSite:
    """Sitio web en memoria que registra cada petición."""

    def __init__(self, pages: dict[str, tuple[str, str | bytes]], robots: str = "") -> None:
        self.pages = pages
        self.robots = robots
        self.requests: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text=self.robots)
        if url not in self.pages:
            return httpx.Response(404)
        content_type, body = self.pages[url]
        return httpx.Response(200, content=body, headers={"Content-Type": content_type})

    def fetcher(self) -> Fetcher:
        client = httpx.Client(transport=httpx.MockTransport(self))
        return Fetcher(CrawlerConfig(retries=0), client=client, sleep=lambda _: None)


def html(*hrefs: str) -> tuple[str, str]:
    links = "".join(f'<a href="{href}">enlace</a>' for href in hrefs)
    return HTML, f"<html><body>{links}</body></html>"


# ---------- enlaces ----------


def test_extrae_enlaces_absolutos_sin_repetir() -> None:
    page = (
        '<a href=" a.pdf ">x</a><a href="a.pdf#p2">x</a><a href="mailto:x@y.es">x</a>'
        '<a href="../otra/">x</a><a href="https://otro.es/b.html">x</a><a>sin href</a>'
    )
    assert extract_links(page, "https://www.boe.es/dir/sub/index.html") == [
        "https://www.boe.es/dir/sub/a.pdf",
        "https://www.boe.es/dir/otra/",
        "https://otro.es/b.html",
    ]


def test_respeta_la_etiqueta_base() -> None:
    page = '<base href="/boja/2026/238/"><a href="x.pdf">x</a>'
    assert extract_links(page, "https://j.es/boja/20261210.html") == [
        "https://j.es/boja/2026/238/x.pdf"
    ]


# ---------- sumario del BOE ----------

SUMARIO: dict[str, Any] = {
    "status": {"code": "200"},
    "data": {
        "sumario": {
            "metadatos": {"publicacion": "BOE", "fecha_publicacion": "20261211"},
            "diario": [
                {
                    "numero": "307",
                    "sumario_diario": {
                        "identificador": "BOE-S-2026-307",
                        "url_pdf": {"texto": "https://www.boe.es/boe/dias/2026/12/11/pdfs/S.pdf"},
                    },
                    "seccion": [
                        {
                            "codigo": "1",
                            "departamento": {
                                "nombre": "MINISTERIO DE HACIENDA",
                                "epigrafe": [
                                    {
                                        "nombre": "Monedas",
                                        "item": {
                                            "identificador": "BOE-A-2026-26020",
                                            "titulo": "Orden sobre monedas",
                                            "url_pdf": {
                                                "szKBytes": "200",
                                                "texto": "https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-26020.pdf",
                                            },
                                        },
                                    }
                                ],
                            },
                        },
                        {
                            "codigo": "2A",
                            "departamento": [
                                {
                                    "nombre": "UNIVERSIDADES",
                                    "item": [
                                        {
                                            "identificador": "BOE-A-2026-26040",
                                            "titulo": "Nombramiento",
                                            "url_pdf": "https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-26040.pdf",
                                        },
                                        {
                                            "identificador": "BOE-A-2026-26040",
                                            "titulo": "Repetido",
                                            "url_pdf": "https://www.boe.es/boe/dias/2026/12/11/pdfs/BOE-A-2026-26040.pdf",
                                        },
                                    ],
                                }
                            ],
                        },
                    ],
                }
            ],
        }
    },
}


def boe_source(**crawl: Any) -> SourceConfig:
    return SourceConfig.model_validate(
        {
            "id": "boe",
            "name": "BOE",
            "mode": "root",
            "root": "https://www.boe.es/",
            "api": {
                "enabled": True,
                "sumario_url": "https://www.boe.es/datosabiertos/api/boe/sumario/{yyyymmdd}",
            },
            "crawl": crawl,
        }
    )


def test_sumario_url() -> None:
    template = "https://www.boe.es/datosabiertos/api/boe/sumario/{yyyymmdd}"
    assert sumario_url(template, date(2026, 12, 11)).endswith("/sumario/20261211")


def test_parse_sumario_recorre_secciones_y_omite_el_sumario() -> None:
    found = parse_sumario(SUMARIO, "boe")
    assert [d.identifier for d in found] == ["BOE-A-2026-26020", "BOE-A-2026-26040"]
    assert found[0].title == "Orden sobre monedas"
    assert all(d.source_id == "boe" for d in found)


def test_parse_sumario_rechaza_json_inesperado() -> None:
    with pytest.raises(ValueError, match="data"):
        parse_sumario({"status": {}}, "boe")


def test_discover_boe_pide_json_y_filtra_patrones() -> None:
    url = "https://www.boe.es/datosabiertos/api/boe/sumario/20261211"
    site = FakeSite({url: ("application/json", json.dumps(SUMARIO))})
    source = boe_source(deny_patterns=["26040"])
    found = discover_boe(site.fetcher(), source, date(2026, 12, 11))
    assert [d.identifier for d in found] == ["BOE-A-2026-26020"]
    assert url in site.requests


def test_discover_boe_dia_sin_boletin() -> None:
    site = FakeSite({})
    assert discover_boe(site.fetcher(), boe_source(), date(2026, 12, 13)) == []


# ---------- BOJA ----------

J = "https://www.juntadeandalucia.es"
DISP = "BOJA26-238-00014-16183-01_00347409.pdf"
DISP2 = "BOJA26-238-00007-16289-01_00347514.pdf"
SUMARIO_BOJA = "BOJA26-238-00012_10000757.pdf"


def boja_site() -> FakeSite:
    return FakeSite(
        {
            f"{J}/boja/20261210.html": html("2026/238/", "/boja/buscador/search.do?x=1"),
            f"{J}/boja/2026/238/": html(DISP, SUMARIO_BOJA, "/boja/2026/238/3", "/boja/2026/"),
            f"{J}/boja/2026/238/3": html("../../2026/238/", DISP2, "../../2026/238/s51.html"),
            f"{J}/boja/2026/238/s51.html": html(DISP),
            f"{J}/boja/2026/": html("/boja/2026/237/"),
            f"{J}/boja/2026/238/{DISP}": ("application/pdf", PDF),
        },
        robots="User-agent: *\nDisallow: /boja/buscador/search.do?\n",
    )


def boja_source() -> SourceConfig:
    return SourceConfig.model_validate(
        {
            "id": "boja",
            "name": "BOJA",
            "mode": "root",
            "root": f"{J}/boja/",
            "discovery": "boja",
            "crawl": {
                "max_depth": 2,
                "allow_patterns": [r"^https://www\.juntadeandalucia\.es/boja/\d{4}/\d+/.*\.pdf$"],
            },
        }
    )


def test_boja_identifica_boletines_y_disposiciones() -> None:
    page = '<a href="2026/238/">i</a><a href="2026/238/c01/">e</a><a href="eboja.html">x</a>'
    assert bulletin_urls(page, f"{J}/boja/20261210.html") == [
        f"{J}/boja/2026/238/",
        f"{J}/boja/2026/238/c01/",
    ]
    assert is_disposition_pdf(f"{J}/boja/2026/238/{DISP}")
    assert not is_disposition_pdf(f"{J}/boja/2026/238/{SUMARIO_BOJA}")


def test_discover_boja_recorre_el_boletin_del_dia(tmp_path: Path) -> None:
    site = boja_site()
    found = list(
        discover_boja(site.fetcher(), boja_source(), date(2026, 12, 10), FrontierStore(tmp_path))
    )
    assert [d.url for d in found] == [f"{J}/boja/2026/238/{DISP}", f"{J}/boja/2026/238/{DISP2}"]
    # no sale del boletín, no descarga PDF al descubrir y respeta robots.txt
    assert f"{J}/boja/2026/" not in site.requests
    assert not any(r.endswith(".pdf") for r in site.requests)
    assert not any("buscador" in r for r in site.requests)
    assert not (tmp_path / "crawl").exists() or not any((tmp_path / "crawl").iterdir())


def test_discover_boja_dia_sin_boletin() -> None:
    assert list(discover_boja(boja_site().fetcher(), boja_source(), date(2026, 12, 13))) == []


# ---------- rastreo BFS ----------

B = "https://www.example.es"


def tree_site() -> FakeSite:
    return FakeSite(
        {
            f"{B}/": html("/a/", "/b/", "/doc0.pdf", "https://otro.es/x.pdf"),
            f"{B}/a/": html("/a/doc1.pdf", "/a/profundo/", "/privado/"),
            f"{B}/b/": html("/b/doc2.pdf", "/b/print?x=1"),
            f"{B}/a/profundo/": html("/a/profundo/doc3.pdf"),
            f"{B}/b/print?x=1": html("/b/oculto.pdf"),
            f"{B}/privado/": html("/privado/secreto.pdf"),
        },
        robots="User-agent: *\nDisallow: /privado/\n",
    )


def crawler(site: FakeSite, store: FrontierStore | None = None, **kw: Any) -> RootCrawler:
    max_pages = kw.pop("max_pages", 100)
    config = CrawlConfig.model_validate({"max_depth": 1, "deny_patterns": [r"\?.*x="], **kw})
    return RootCrawler(site.fetcher(), config, "web", store, max_pages=max_pages)


def test_bfs_respeta_profundidad_dominio_deny_y_robots() -> None:
    site = tree_site()
    urls = [d.url for d in crawler(site).run([f"{B}/"], key="web")]
    assert urls == [f"{B}/doc0.pdf", f"{B}/a/doc1.pdf", f"{B}/b/doc2.pdf"]
    assert f"{B}/a/profundo/" not in site.requests  # profundidad 2 > max_depth 1
    assert f"{B}/b/print?x=1" not in site.requests  # deny_patterns
    assert f"{B}/privado/" not in site.requests  # robots.txt


def test_bfs_allow_patterns_filtra_pdf() -> None:
    urls = [d.url for d in crawler(tree_site(), allow_patterns=["/b/"]).run([f"{B}/"], "web")]
    assert urls == [f"{B}/b/doc2.pdf"]


def test_frontera_persistente_y_reanudable(tmp_path: Path) -> None:
    store = FrontierStore(tmp_path)
    site = tree_site()
    first = [d.url for d in crawler(site, store, max_pages=2).run([f"{B}/"], key="web")]
    assert first == [f"{B}/doc0.pdf", f"{B}/a/doc1.pdf"]
    saved = store.load("web")
    assert saved is not None and [url for url, _ in saved.pending] == [f"{B}/b/"]

    site2 = tree_site()
    second = [d.url for d in crawler(site2, store, max_pages=2).run([f"{B}/"], key="web")]
    assert second == [f"{B}/b/doc2.pdf"]
    assert f"{B}/" not in site2.requests  # no repite páginas ya visitadas
    assert store.load("web") is None  # terminado: frontera borrada


def test_fresh_descarta_la_frontera(tmp_path: Path) -> None:
    store = FrontierStore(tmp_path)
    list(crawler(tree_site(), store, max_pages=1).run([f"{B}/"], key="web"))
    urls = [d.url for d in crawler(tree_site(), store).run([f"{B}/"], key="web", fresh=True)]
    assert urls == [f"{B}/doc0.pdf", f"{B}/a/doc1.pdf", f"{B}/b/doc2.pdf"]


# ---------- CLI ----------


def write_config(tmp_path: Path) -> Path:
    config = AppConfig.model_validate(
        {
            "sources": [boja_source().model_dump(mode="json")],
            "storage": {"path": str(tmp_path / "store")},
        }
    )
    path = tmp_path / "config.yaml"
    path.write_text(json.dumps(config.model_dump(mode="json")), encoding="utf-8")
    return path


def test_cli_crawl_ingiere_nuevos_y_omite_conocidos(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = boja_site()
    monkeypatch.setattr(cli, "Fetcher", lambda _config: site.fetcher())
    config = write_config(tmp_path)
    args = ["crawl", "--source", "boja", "--date", "2026-12-10", "--config", str(config)]

    dry = CliRunner().invoke(cli.app, [*args, "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert "2 PDF descubiertos" in dry.output

    first = CliRunner().invoke(cli.app, [*args, "--limit", "1"])
    assert first.exit_code == 0, first.output
    assert "1 PDF nuevos, 0 ya conocidos" in first.output

    # --limit cortó el rastreo: la siguiente ejecución lo reanuda desde la frontera guardada.
    # DISP2 no existe en el sitio simulado: se informa del error y el código de salida es 1.
    second = CliRunner().invoke(cli.app, args)
    assert second.exit_code == 1
    assert "Error" in second.output and "0 PDF nuevos" in second.output

    # Rastreo completo: el PDF ya ingerido se reconoce por su URL y no se vuelve a pedir.
    site.requests.clear()
    third = CliRunner().invoke(cli.app, args)
    assert "1 ya conocidos" in third.output
    assert f"{J}/boja/2026/238/{DISP}" not in site.requests


def test_cli_crawl_fuente_desconocida(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        cli.app, ["crawl", "--source", "nada", "--config", str(write_config(tmp_path))]
    )
    assert result.exit_code != 0


def test_estrategia_de_descubrimiento() -> None:
    assert boe_source().discovery_strategy == "boe_api"
    assert boja_source().discovery_strategy == "boja"
    plain = SourceConfig(id="w", name="W", mode="root", root="https://w.es/")
    assert plain.discovery_strategy == "crawl"
    with pytest.raises(ValueError, match="boe_api"):
        SourceConfig(id="w", name="W", mode="root", root="https://w.es/", discovery="boe_api")


def test_contexto_y_titulo_de_cada_pdf_del_boja() -> None:
    from boeclaro.agent.discover import Discovered, title_from_context
    from boeclaro.agent.discover.links import extract_links_with_context

    page = (
        "<h3>Consejería</h3><p>Resolución de 1 de diciembre de 2026, de la Delegación en "
        "Málaga, por la que se convoca algo. Texto de la disposición.</p>"
        '<a href="a.pdf">Descargar PDF</a><a href="/aviso">aviso</a>'
        "<p>Orden de 2 de diciembre de 2026, por la que se regula otra cosa en Sevilla.</p>"
        '<script>var malaga = 1;</script><a href="b.pdf">Descargar PDF</a>'
    )
    links = dict(extract_links_with_context(page, f"{J}/boja/2026/238/3"))
    a, b = links[f"{J}/boja/2026/238/a.pdf"], links[f"{J}/boja/2026/238/b.pdf"]
    assert "Málaga" in a and "Sevilla" not in a
    assert "Sevilla" in b and "Málaga" not in b and "malaga" not in b  # sin scripts
    assert title_from_context(a) == (
        "Resolución de 1 de diciembre de 2026, de la Delegación en Málaga, "
        "por la que se convoca algo."
    )
    found = Discovered(url="u", source_id="boja", context=a)
    assert found.matches(["malaga"]) and found.matches(["MÁLAGA", "convoca"])
    assert not found.matches(["malaga", "sevilla"])


def test_cli_crawl_match_filtra_por_titulo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = "https://www.boe.es/datosabiertos/api/boe/sumario/20261211"
    site = FakeSite({url: ("application/json", json.dumps(SUMARIO))})
    monkeypatch.setattr(cli, "Fetcher", lambda _config: site.fetcher())
    config = AppConfig.model_validate(
        {"sources": [boe_source().model_dump(mode="json")], "storage": {"path": str(tmp_path)}}
    )
    path = tmp_path / "config.yaml"
    path.write_text(json.dumps(config.model_dump(mode="json")), encoding="utf-8")
    result = CliRunner().invoke(
        cli.app,
        [
            "crawl",
            "--source",
            "boe",
            "--date",
            "2026-12-11",
            "--dry-run",
            "--match",
            "MONEDAS",
            "--config",
            str(path),
        ],
    )
    assert result.exit_code == 0, result.output
    assert "BOE-A-2026-26020" in result.output and "26040" not in result.output
    assert "1 PDF descubiertos" in result.output
