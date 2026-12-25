"""CLI de BOE·BOJA Claro."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Event
from typing import Annotated

import typer

from boeclaro.agent.discover import Discovered
from boeclaro.agent.discover.boe_api import discover_boe
from boeclaro.agent.discover.boja import discover_boja
from boeclaro.agent.discover.root_crawler import DEFAULT_MAX_PAGES, FrontierStore, RootCrawler
from boeclaro.agent.discover.url_list import discover_urls
from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.agent.ingest import IngestResult, ingest_file, ingest_url
from boeclaro.agent.summarize import PROMPT_VERSION, SummarizeError, Summarizer
from boeclaro.config import AppConfig, SourceConfig, load_config
from boeclaro.llm.base import LlmClient, LlmError, make_client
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
    logging.getLogger("httpx").setLevel(logging.WARNING)
    from boeclaro.envfile import load_dotenv

    # .env en la carpeta actual o en la raíz del repo (está en .gitignore)
    load_dotenv(Path(".env")) or load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def _report(origin: str, result: IngestResult) -> None:
    # Sin flechas ni símbolos fuera de cp1252: la consola de Windows con salida
    # redirigida no los puede codificar y la orden fallaría tras ingerir.
    typer.echo(f"{result.doc_id}: {result.status} ({result.paragraphs} párrafos) <- {origin}")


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


def _days(day: date | None, since: date | None) -> list[date]:
    today = date.today()
    if since is not None:
        if since > today:
            raise typer.BadParameter("--since no puede ser una fecha futura", param_hint="--since")
        return [since + timedelta(days=n) for n in range((today - since).days + 1)]
    return [day or today]


def _discover(
    source: SourceConfig,
    fetcher: Fetcher,
    frontiers: FrontierStore,
    days: list[date],
    *,
    fresh: bool,
    max_pages: int,
) -> Iterator[Discovered]:
    strategy = source.discovery_strategy
    if strategy == "urls":
        yield from discover_urls(source)
    elif strategy == "crawl":
        assert source.root is not None  # validado al cargar la configuración
        crawler = RootCrawler(fetcher, source.crawl, source.id, frontiers, max_pages=max_pages)
        yield from crawler.run([str(source.root)], key=source.id, fresh=fresh)
    else:
        for day in days:
            if strategy == "boe_api":
                yield from discover_boe(fetcher, source, day)
            else:
                yield from discover_boja(fetcher, source, day, frontiers, fresh=fresh)


@app.command()
def crawl(
    source: Annotated[str, typer.Option(help="Id de la fuente del YAML.")],
    day: Annotated[
        datetime | None,
        typer.Option("--date", formats=["%Y-%m-%d"], help="Día del boletín (por defecto, hoy)."),
    ] = None,
    since: Annotated[
        datetime | None,
        typer.Option(formats=["%Y-%m-%d"], help="Desde este día hasta hoy, ambos incluidos."),
    ] = None,
    limit: Annotated[
        int | None, typer.Option(min=1, help="Máximo de PDF nuevos a procesar.")
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Solo lista lo descubierto; no descarga PDF.")
    ] = False,
    fresh: Annotated[
        bool, typer.Option(help="Descarta la frontera guardada y empieza de cero.")
    ] = False,
    max_pages: Annotated[
        int, typer.Option(min=1, help="Páginas HTML como máximo por rastreo.")
    ] = DEFAULT_MAX_PAGES,
    match: Annotated[
        list[str] | None,
        typer.Option(
            help="Solo PDF cuyo título o texto contenga esto (sin tildes; repetible = todos)."
        ),
    ] = None,
    config: ConfigOption = None,
) -> None:
    """Descubre PDF (sumario del BOE, boletín del BOJA o rastreo) e ingiere los nuevos."""
    cfg = load_config(config)
    matches = [s for s in cfg.sources if s.id == source]
    if not matches:
        raise typer.BadParameter(f"No existe la fuente '{source}'", param_hint="--source")
    days = _days(day.date() if day else None, since.date() if since else None)
    store = LocalStore(cfg.storage.path)
    frontiers = FrontierStore(cfg.storage.path)

    found = known = failures = 0
    with Fetcher(cfg.crawler) as fetcher:
        discovered = _discover(
            matches[0], fetcher, frontiers, days, fresh=fresh, max_pages=max_pages
        )
        try:
            for item in discovered:
                if match and not item.matches(match):
                    continue
                if not dry_run and store.find_by_url(item.url) is not None:
                    known += 1  # los PDF oficiales no cambian: no se vuelven a pedir
                    continue
                if limit is not None and found >= limit:
                    break
                found += 1
                if dry_run:
                    label = f"{item.identifier}: " if item.identifier else ""
                    title = f"\n    {item.title[:160]}" if item.title else ""
                    typer.echo(f"{label}{item.url}{title}")
                    continue
                try:
                    _report(item.url, ingest_url(store, fetcher, item.url, item.source_id))
                except FetchError as exc:
                    failures += 1
                    typer.echo(f"Error: {exc}", err=True)
        except FetchError as exc:
            failures += 1
            typer.echo(f"Error en el descubrimiento: {exc}", err=True)
    if dry_run:
        typer.echo(f"{source}: {found} PDF descubiertos")
    else:
        typer.echo(f"{source}: {found - failures} PDF nuevos, {known} ya conocidos")
    if failures:
        raise typer.Exit(code=1)


def _client_factory(cfg: AppConfig) -> LlmClient:
    return make_client(cfg.llm)


# Sustituible en tests para no llamar a un LLM real.
client_factory = _client_factory


@app.command()
def summarize(
    doc: Annotated[list[str] | None, typer.Option(help="Id del documento (repetible).")] = None,
    all_docs: Annotated[
        bool, typer.Option("--all", help="Todos los documentos sin resumen actual.")
    ] = False,
    force: Annotated[bool, typer.Option(help="Rehace aunque ya exista resumen.")] = False,
    config: ConfigOption = None,
) -> None:
    """Resume documentos ingeridos con el LLM y verifica cada cita."""
    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    ids = list(doc or [])
    if all_docs:
        ids += [i for i in store.document_ids() if i not in ids]
    if not ids:
        raise typer.BadParameter("Indica --doc o --all")

    summarizer = Summarizer(client_factory(cfg), cfg.llm, cfg.summary)
    failures = 0
    for doc_id in ids:
        document = store.get(doc_id)
        if document is None:
            typer.echo(f"Error: no existe el documento {doc_id}", err=True)
            failures += 1
            continue
        previous = store.get_summary(doc_id)
        if previous and previous.prompt_version == PROMPT_VERSION and not force:
            typer.echo(f"{doc_id}: ya resumido con {PROMPT_VERSION} (usa --force para rehacer)")
            continue
        try:
            summary = summarizer.run(document)
        except (LlmError, SummarizeError) as exc:
            typer.echo(f"Error en {doc_id}: {exc}", err=True)
            failures += 1
            continue
        store.save_summary(summary)
        total = len(summary.points)
        typer.echo(
            f"{doc_id}: {summary.resumen.titulo_llano} — {total - summary.unverified}/{total} "
            f"puntos verificados ({summary.input_tokens}+{summary.output_tokens} tokens)"
        )
        for point in summary.points:
            mark = "✓" if point.verified else "✗"
            typer.echo(f"  {mark} [{point.kind}] {point.text}")
    if failures:
        raise typer.Exit(code=1)


@app.command()
def reprocess(
    doc: Annotated[list[str] | None, typer.Option(help="Id del documento (repetible).")] = None,
    all_docs: Annotated[bool, typer.Option("--all", help="Todos los documentos.")] = False,
    config: ConfigOption = None,
) -> None:
    """Vuelve a extraer y segmentar desde el PDF guardado y reverifica su resumen."""
    from boeclaro.agent.ingest import process_pdf
    from boeclaro.agent.verify import verify

    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    ids = list(doc or []) + (store.document_ids() if all_docs else [])
    if not ids:
        raise typer.BadParameter("Indica --doc o --all")
    failures = 0
    for doc_id in dict.fromkeys(ids):
        old = store.get(doc_id)
        if old is None:
            typer.echo(f"Error: no existe el documento {doc_id}", err=True)
            failures += 1
            continue
        pdf = store.pdf_path(old.sha256).read_bytes()
        new = process_pdf(
            pdf,
            name=old.url or doc_id,
            url=old.url,
            source_id=old.source_id,
            fetched_at=old.fetched_at,
            etag=old.etag,
            last_modified=old.last_modified,
        )
        if new.id != doc_id:
            typer.echo(f"Error: {doc_id} cambiaría de id a {new.id}; no se toca", err=True)
            failures += 1
            continue
        store.save(new, pdf)
        line = f"{doc_id}: {len(old.paragraphs)} → {len(new.paragraphs)} párrafos"
        summary = store.get_summary(doc_id)
        if summary is not None:
            points = verify(summary.resumen, new.paragraphs)
            store.save_summary(summary.model_copy(update={"points": points}))
            ok = sum(p.verified for p in points)
            line += f"; resumen reverificado: {ok}/{len(points)} puntos"
        typer.echo(line)
    if failures:
        raise typer.Exit(code=1)


MANUAL_MODEL = "manual (redactado en local)"


@app.command("import-summary")
def import_summary(
    doc: Annotated[str, typer.Option(help="Id del documento.")],
    file: Annotated[
        Path, typer.Option(help="JSON con el formato Resumen (§4.4).", exists=True, dir_okay=False)
    ],
    model: Annotated[str, typer.Option(help="Quién redactó el resumen.")] = MANUAL_MODEL,
    config: ConfigOption = None,
) -> None:
    """Importa un resumen redactado fuera del LLM y verifica cada cita como si lo fuera."""
    from datetime import UTC

    from pydantic import ValidationError

    from boeclaro.agent.summary_models import Resumen, StoredSummary
    from boeclaro.agent.verify import verify

    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    document = store.get(doc)
    if document is None:
        raise typer.BadParameter(f"No existe el documento {doc}", param_hint="--doc")
    try:
        resumen = Resumen.model_validate_json(file.read_text(encoding="utf-8"))
    except ValidationError as exc:
        typer.echo(f"Error: el JSON no cumple el formato del resumen:\n{exc}", err=True)
        raise typer.Exit(code=1) from exc
    summary = StoredSummary(
        doc_id=doc,
        model=model,
        prompt_version=PROMPT_VERSION,
        created_at=datetime.now(UTC),
        input_tokens=0,
        output_tokens=0,
        chunks=1,
        resumen=resumen,
        points=verify(resumen, document.paragraphs),
    )
    total = len(summary.points)
    if total == 0 or summary.unverified == total:
        typer.echo("Error: ningún punto tiene una cita verificada; no se guarda.", err=True)
        raise typer.Exit(code=1)
    store.save_summary(summary)
    typer.echo(f"{doc}: {total - summary.unverified}/{total} puntos verificados")
    for point in summary.points:
        mark = "✓" if point.verified else "✗"
        typer.echo(f"  {mark} [{point.kind}] {point.text}")
        for cite in point.citations:
            if not cite.valid:
                typer.echo(f"      cita no válida ({cite.score:.0f}): {cite.anchor} «{cite.quote}»")


@app.command("export-web")
def export_web(
    out: Annotated[Path, typer.Option(help="Carpeta de salida.")] = Path("web/public/data"),
    config: ConfigOption = None,
) -> None:
    """Exporta documentos, resúmenes e imágenes de página para la web estática."""
    from boeclaro.export_web import export

    cfg = load_config(config)
    data_dir = Path("data")
    has_tabla = (data_dir / "normas.yaml").exists()
    index = export(LocalStore(cfg.storage.path), out, data_dir if has_tabla else None)
    summarized = sum(1 for e in index if e["summary"])
    typer.echo(f"Exportados {len(index)} documentos ({summarized} con resumen) en {out}")


@app.command("upload-pages")
def upload_pages_cmd(
    pages: Annotated[Path, typer.Option(help="Carpeta de imágenes de página.")] = Path(
        "web/public/data/pages"
    ),
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Solo lista lo que se subiría.")
    ] = False,
) -> None:
    """Sube a Cloudflare R2 las imágenes de página nuevas (claves R2_* en .env)."""
    from boeclaro.r2 import R2ConfigError, R2Settings, S3ObjectStore, upload_pages

    try:
        settings = R2Settings.from_env()
    except R2ConfigError as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(1) from exc
    result = upload_pages(pages, S3ObjectStore(settings), dry_run=dry_run)
    verb = "Se subirían" if dry_run else "Subidas"
    typer.echo(f"{verb} {len(result.uploaded)} imágenes a R2; {result.skipped} ya estaban.")


@app.command()
def worker() -> None:
    """Mantiene el contenedor worker disponible hasta implementar la cola en M6."""
    typer.echo("Worker inicializado; la cola se implementará en un hito posterior.")
    Event().wait()


# Al final porque ese módulo usa opciones y ``client_factory`` de este.
from boeclaro import cli_oposiciones  # noqa: E402

app.add_typer(cli_oposiciones.app)

if __name__ == "__main__":
    app()
