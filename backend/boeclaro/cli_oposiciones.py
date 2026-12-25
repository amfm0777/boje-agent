"""Órdenes de oposiciones: datos, normas y material de estudio."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from boeclaro.agent.calendario import load_festivos
from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.agent.material import (
    PROMPT_COMPROBACION,
    PROMPT_TEMA,
    FuentesError,
    Material,
    MaterialError,
    cambios,
    generar,
    load_material,
    save_material,
)
from boeclaro.agent.normas import (
    buscar_norma,
    comprobar_titulo,
    descargar_norma,
    fuentes,
    load_tabla,
    referencias,
    seleccionar,
)
from boeclaro.agent.oposicion import (
    PROMPT_OPOSICION,
    DatosOposicion,
    Oposicion,
    construir,
    extraer_datos,
)
from boeclaro.agent.temario import TemarioError, es_oposicion
from boeclaro.config import load_config
from boeclaro.export_web import actualizar_material, load_publicada
from boeclaro.llm.ask import load_prompt
from boeclaro.llm.base import LlmError
from boeclaro.storage import LocalStore

ConfigOption = Annotated[
    Path | None,
    typer.Option("--config", help="Ruta del YAML (por defecto, CONFIG_PATH o config.yaml)."),
]
DataOption = Annotated[Path, typer.Option("--data", help="Carpeta de datos versionados.")]
DATA = Path("data")
app = typer.Typer()
PLANTILLA = Path("plantillas") / "oposicion.md"


def _normas_cache(store: LocalStore) -> Path:
    return store.root / "normas"


@app.command()
def oposicion(
    doc: Annotated[list[str] | None, typer.Option(help="Id del documento (repetible).")] = None,
    all_docs: Annotated[
        bool, typer.Option("--all", help="Todas las oposiciones detectadas y sin procesar.")
    ] = False,
    force: Annotated[bool, typer.Option(help="Rehace, o procesa aunque no se detecte.")] = False,
    file: Annotated[
        Path | None, typer.Option(help="JSON ya redactado, en vez del LLM.", exists=True)
    ] = None,
    publicada: Annotated[
        datetime | None,
        typer.Option("--fecha-publicacion", formats=["%Y-%m-%d"], help="Para el BOJA."),
    ] = None,
    data: DataOption = DATA,
    config: ConfigOption = None,
) -> None:
    """Extrae y verifica los datos de las convocatorias de oposición."""
    from boeclaro import cli  # aquí: cli importa este módulo al cargarse

    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    ids = list(doc or []) + (store.document_ids() if all_docs else [])
    if not ids:
        raise typer.BadParameter("Indica --doc o --all")
    if len(ids) > 1 and (file or publicada):
        raise typer.BadParameter("--file y --fecha-publicacion necesitan un solo --doc")
    festivos = load_festivos(data / "festivos.yaml")
    failures = 0
    for doc_id in dict.fromkeys(ids):
        document = store.get(doc_id)
        if document is None:
            typer.echo(f"Error: no existe el documento {doc_id}", err=True)
            failures += 1
            continue
        explicito = doc_id in (doc or [])
        if not es_oposicion(document) and not (force and explicito):
            if explicito:
                typer.echo(f"{doc_id}: no parece una oposición (usa --force para procesarla)")
            continue
        if store.get_oposicion(doc_id) and not force:
            typer.echo(f"{doc_id}: ya procesada (usa --force para rehacer)")
            continue
        try:
            if file:
                datos = DatosOposicion.model_validate_json(file.read_text(encoding="utf-8"))
                model = cli.MANUAL_MODEL
            else:
                prompt = load_prompt(data / PLANTILLA, PROMPT_OPOSICION)
                datos, model = extraer_datos(cli.client_factory(cfg), cfg.llm, prompt, document)
            result = construir(
                datos,
                document,
                model=model,
                festivos=festivos,
                publicacion=publicada.date() if publicada else None,
            )
        except (LlmError, TemarioError, ValidationError) as exc:
            typer.echo(f"Error en {doc_id}: {exc}", err=True)
            failures += 1
            continue
        store.save_oposicion(result)
        typer.echo(
            f"{doc_id}: {result.datos.denominacion.valor} - {len(result.temas)} temas, "
            f"{len(result.datos.requisitos)} requisitos, {len(result.descartes)} descartes"
        )
        for descarte in result.descartes:
            typer.echo(f"  descartado: {descarte}")
    if failures:
        raise typer.Exit(code=1)


@app.command()
def normas(data: DataOption = DATA, config: ConfigOption = None) -> None:
    """Busca en el BOE las normas citadas en los temarios que aún no están en la tabla."""
    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    tabla = load_tabla(data)
    path = data / "normas_boe.json"
    auto = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    refs = [r.ref for c in tabla.claves for r in c.normas]
    for doc_id in store.document_ids():
        if op := store.get_oposicion(doc_id):
            refs += [r for t in op.temas for r in referencias(t.texto)]
    pendientes = [r for r in dict.fromkeys(refs) if r not in tabla.normas]
    try:
        with Fetcher(cfg.crawler) as fetcher:
            for ref, norma in tabla.normas.items():
                if ref not in auto:  # escrita a mano: se comprueba siempre
                    comprobar_titulo(fetcher, norma)
            for ref in pendientes:
                norma = buscar_norma(fetcher, ref)
                auto[ref] = norma.model_dump()
                typer.echo(f"{ref}: {norma.id or 'no está en la legislación consolidada'}")
    except (FetchError, ValueError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    finally:
        path.write_text(
            json.dumps(auto, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
    typer.echo(f"{len(pendientes)} normas nuevas; {len(auto)} en la tabla")


@app.command()
def material(
    doc: Annotated[str, typer.Option(help="Id de la oposición.")],
    tema: Annotated[
        list[str] | None, typer.Option(help="Código bloque-número, p. ej. 1-6 (repetible).")
    ] = None,
    limit: Annotated[int, typer.Option(help="Máximo de temas nuevos.", min=1)] = 5,
    force: Annotated[bool, typer.Option(help="Rehace los temas indicados.")] = False,
    revisar: Annotated[
        bool, typer.Option("--revisar", help="Solo comprueba si han cambiado las normas.")
    ] = False,
    web: Annotated[
        Path | None,
        typer.Option(help="Datos de la web (web/public/data), si no hay almacén local."),
    ] = None,
    data: DataOption = DATA,
    config: ConfigOption = None,
) -> None:
    """Genera esquema y test de los temas que faltan; se puede cortar y repetir."""
    from boeclaro import cli  # aquí: cli importa este módulo al cargarse

    cfg = load_config(config)
    store = LocalStore(cfg.storage.path)
    publicada = web / "oposiciones" / f"{doc}.json" if web else None
    if publicada and publicada.exists():
        op: Oposicion | None = load_publicada(publicada)
    else:
        op = store.get_oposicion(doc)
    if op is None:
        raise typer.BadParameter(f"{doc} no está procesada: ejecuta antes `boeclaro oposicion`")
    if desconocidos := set(tema or []) - {t.codigo for t in op.temas}:
        raise typer.BadParameter(f"No existen los temas {sorted(desconocidos)}")
    tabla = load_tabla(data)
    cache, hoy = _normas_cache(store), date.today()
    hechos = failures = sin_fuentes = 0
    with Fetcher(cfg.crawler) as fetcher:
        for t in op.temas:
            if tema and t.codigo not in tema:
                continue
            fts = fuentes(t.texto, tabla)
            previo = load_material(data, fts)
            if revisar:
                if previo:
                    _revisar(fetcher, previo, cache, hoy, data)
                continue
            if not fts.con_texto or (previo and not force):
                continue
            if hechos + failures >= limit:
                break
            try:
                textos = [
                    (e, seleccionar(descargar_norma(fetcher, e.id, cache, hoy), e.articulos))
                    for e in fts.con_texto
                    if e.id
                ]
                nuevo = generar(
                    cli.client_factory(cfg),
                    cfg.llm,
                    prompt=load_prompt(data / PLANTILLA, PROMPT_TEMA),
                    prompt_comprobacion=load_prompt(data / PLANTILLA, PROMPT_COMPROBACION),
                    enunciado=t.texto,
                    fuentes=fts,
                    textos=textos,
                )
            except FuentesError as exc:  # no gasta cupo: no debe impedir que avancen los demás
                typer.echo(f"Tema {t.codigo}: no se publica: {exc}", err=True)
                sin_fuentes += 1
                continue
            except (MaterialError, FetchError) as exc:
                typer.echo(f"Tema {t.codigo}: no se publica: {exc}", err=True)
                failures += 1
                continue
            except LlmError as exc:  # límite de uso: lo hecho ya está guardado
                typer.echo(f"Tema {t.codigo}: {exc}. Repite la orden para seguir.", err=True)
                raise typer.Exit(code=1) from exc
            save_material(data, nuevo)
            hechos += 1
            typer.echo(
                f"Tema {t.codigo}: {len(nuevo.esquema)} puntos, {len(nuevo.test)} preguntas, "
                f"{len(nuevo.descartes)} descartes ({nuevo.clave})"
            )
            for descarte in nuevo.descartes:
                typer.echo(f"  descartado: {descarte}")
    if failures or sin_fuentes:
        raise typer.Exit(code=1)


@app.command("actualizar-material")
def actualizar_material_cmd(
    web: Annotated[Path, typer.Option(help="Datos de la web.")] = Path("web/public/data"),
    data: DataOption = DATA,
) -> None:
    """Pone en la web el material nuevo sin necesitar el almacén local."""
    typer.echo(f"{actualizar_material(web, data)} temas con material en la web")


def _revisar(fetcher: Fetcher, previo: Material, cache: Path, hoy: date, data: Path) -> None:
    actuales = {
        n.id: descargar_norma(fetcher, n.id, cache, hoy, refrescar=True) for n in previo.normas
    }
    changed = cambios(previo, actuales)
    typer.echo(f"{previo.clave}: {', '.join(changed) if changed else 'sin cambios'}")
    if bool(changed) != previo.pendiente_revision:
        save_material(data, previo.model_copy(update={"pendiente_revision": bool(changed)}))
