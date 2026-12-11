"""CLI de BOE·BOJA Claro."""

from __future__ import annotations

import logging
from pathlib import Path
from threading import Event
from typing import Annotated

import typer

from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.agent.ingest import IngestResult, ingest_file, ingest_url
from boeclaro.config import AppConfig, load_config
from boeclaro.storage import LocalStore

app = typer.Typer(help="Herramientas de BOE·BOJA Claro.")

ConfigOption = Annotated[
    Path | None,
    typer.Option("--config", help="Ruta del YAML (por defecto, CONFIG_PATH o config.yaml)."),
]


@app.callback()
def main() -> None:
    """Herramientas de BOE·BOJA Claro."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def _report(origin: str, result: IngestResult) -> None:
    typer.echo(f"{result.doc_id}: {result.status} ({result.paragraphs} párrafos) ← {origin}")


@app.command()
def ingest(
    url: Annotated[list[str] | None, typer.Option(help="URL de un PDF (repetible).")] = None,
    file: Annotated[
        list[Path] | None, typer.Option(help="PDF local (repetible).", exists=True, dir_okay=False)
    ] = None,
    source: Annotated[str | None, typer.Option(help="Fuente en modo 'urls' del YAML.")] = None,
    config: ConfigOption = None,
) -> None:
    """Ingesta puntual: descarga, deduplica, extrae y segmenta en párrafos con ancla."""
    cfg: AppConfig = load_config(config)
    targets: list[tuple[str, str | None]] = [(u, None) for u in url or []]
    if source is not None:
        matches = [s for s in cfg.sources if s.id == source]
        if not matches:
            raise typer.BadParameter(f"No existe la fuente '{source}'", param_hint="--source")
        if matches[0].mode != "urls":
            raise typer.BadParameter(
                f"La fuente '{source}' es de modo '{matches[0].mode}'; usa 'crawl' (M3)",
                param_hint="--source",
            )
        targets += [(str(u), source) for u in matches[0].urls]
    if not targets and not file:
        raise typer.BadParameter("Indica --url, --file o --source")

    store = LocalStore(cfg.storage.path)
    failures = 0
    for path in file or []:
        _report(str(path), ingest_file(store, path))
    with Fetcher(cfg.crawler) as fetcher:
        for target, source_id in targets:
            try:
                _report(target, ingest_url(store, fetcher, target, source_id))
            except FetchError as exc:
                failures += 1
                typer.echo(f"Error: {exc}", err=True)
    if failures:
        raise typer.Exit(code=1)


@app.command()
def worker() -> None:
    """Mantiene el contenedor worker disponible hasta implementar la cola en M6."""
    typer.echo("Worker inicializado; la cola se implementará en un hito posterior.")
    Event().wait()


if __name__ == "__main__":
    app()
