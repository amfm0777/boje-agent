"""Material de estudio por tema: esquema y test con citas verificadas.

Se guarda en ``data/material/<clave>.json`` (versionado), por tema y no por oposición, para
reutilizarlo. Cada punto y cada pregunta citan un artículo; las preguntas pasan además una
segunda comprobación en la que el modelo responde sin ver la solución.
"""

from __future__ import annotations

import random
import re
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from boeclaro.agent.models import Paragraph
from boeclaro.agent.normas import Articulo, Enlace, FuentesTema
from boeclaro.agent.summarize import estimate_tokens
from boeclaro.agent.summary_models import Cita, _Strict
from boeclaro.agent.verify import verify_citation
from boeclaro.config import LlmConfig
from boeclaro.llm.ask import ask_json
from boeclaro.llm.base import LlmClient

PROMPT_TEMA = "tema-v1"
PROMPT_COMPROBACION = "comprobacion-v1"
MIN_PUNTOS = 5
MIN_PREGUNTAS = 5
MARGEN_TOKENS = 3_000


class MaterialError(Exception):
    """El tema no alcanza el mínimo publicable."""


class FuentesError(MaterialError):
    """Los artículos no sirven tal como están; no se ha gastado ninguna petición al LLM."""


class PuntoEsquema(_Strict):
    titulo: str
    texto: str
    citas: list[Cita]


class Pregunta(_Strict):
    pregunta: str
    opciones: list[str]
    correcta: int
    explicacion: str
    citas: list[Cita]


class TemaGenerado(_Strict):
    esquema: list[PuntoEsquema]
    test: list[Pregunta]


class Respuestas(_Strict):
    respuestas: list[int] = Field(description="Posición correcta de cada pregunta, o -1")


class NormaUsada(BaseModel):
    id: str
    titulo: str
    articulos: str | None
    versiones: dict[str, str]


class Material(BaseModel):
    clave: str
    enunciado: str
    model: str
    prompt_version: str
    created_at: datetime
    parcial: bool
    pendiente_revision: bool = False
    normas: list[NormaUsada]
    esquema: list[PuntoEsquema]
    test: list[Pregunta]
    descartes: list[str]


def _render(articulos: list[Articulo]) -> str:
    return "\n\n".join(f"[{a.anchor}] {a.texto}" for a in articulos)


def _como_parrafos(articulos: list[Articulo]) -> dict[str, Paragraph]:
    return {
        a.anchor: Paragraph(
            anchor=a.anchor,
            doc_id=a.anchor.split("#")[0],
            page=1,
            ord=1,
            heading_path=[],
            text=a.texto,
            char_start=0,
            char_end=len(a.texto),
            boxes=[],
        )
        for a in articulos
    }


def _baraja(pregunta: Pregunta) -> Pregunta:
    """Los modelos tienden a poner la correcta en la misma posición."""
    orden = list(range(len(pregunta.opciones)))
    random.Random(pregunta.pregunta).shuffle(orden)
    return pregunta.model_copy(
        update={
            "opciones": [pregunta.opciones[i] for i in orden],
            "correcta": orden.index(pregunta.correcta),
        }
    )


def _otro_alfabeto(*textos: str) -> bool:
    """Los modelos cuelan a veces letras o cifras de otra escritura («१५ días»)."""
    return any(ch.isalnum() and ord(ch) >= 0x250 for t in textos for ch in t)


def _valida(p: Pregunta) -> bool:
    return (
        len(p.opciones) == 4
        and len({o.strip().lower() for o in p.opciones}) == 4
        and 0 <= p.correcta < 4
        and not _otro_alfabeto(p.pregunta, p.explicacion, *p.opciones)
    )


def _comprobar(
    client: LlmClient,
    llm: LlmConfig,
    prompt: str,
    test: list[Pregunta],
    articulos: dict[str, Articulo],
) -> list[int]:
    citados = {c.ancla: articulos[c.ancla] for p in test for c in p.citas}
    preguntas = "\n\n".join(
        f"Pregunta {i} (artículos: {', '.join(c.ancla for c in p.citas)}): {p.pregunta}\n"
        + "\n".join(f"  {j}) {o}" for j, o in enumerate(p.opciones))
        for i, p in enumerate(test, start=1)
    )
    user = f"Artículos:\n{_render(list(citados.values()))}\n\n{preguntas}"
    reply, _ = ask_json(
        client, system=prompt, user=user, schema=Respuestas, max_attempts=llm.max_attempts
    )
    if len(reply.respuestas) != len(test):
        raise MaterialError("la comprobación no devolvió una respuesta por pregunta")
    return reply.respuestas


def generar(
    client: LlmClient,
    llm: LlmConfig,
    *,
    prompt: str,
    prompt_comprobacion: str,
    enunciado: str,
    fuentes: FuentesTema,
    textos: list[tuple[Enlace, list[Articulo]]],
) -> Material:
    todos = [a for _, arts in textos for a in arts]
    if not todos:
        raise FuentesError("ninguna norma del tema tiene los artículos indicados")
    user = f"Tema: {enunciado}\n\nArtículos:\n{_render(todos)}"
    if estimate_tokens(user) > llm.max_input_tokens - MARGEN_TOKENS:
        raise FuentesError("los artículos superan llm.max_input_tokens: acótalos en normas.yaml")
    generado, model = ask_json(
        client, system=prompt, user=user, schema=TemaGenerado, max_attempts=llm.max_attempts
    )

    paragraphs = _como_parrafos(todos)
    descartes: list[str] = []

    def citas_validas(citas: list[Cita]) -> list[Cita]:
        checked = [verify_citation(c, paragraphs) for c in citas]
        return [Cita(ancla=c.anchor, quote=c.quote) for c in checked if c.valid]

    esquema: list[PuntoEsquema] = []
    for punto in generado.esquema:
        citas = citas_validas(punto.citas)
        if citas and not _otro_alfabeto(punto.titulo, punto.texto):
            titulo = re.sub(r"^\d+[.)]\s*", "", punto.titulo)  # la web ya numera
            esquema.append(punto.model_copy(update={"citas": citas, "titulo": titulo}))
        else:
            descartes.append(f"punto no válido: {punto.titulo}")
    test: list[Pregunta] = []
    for p in generado.test:
        citas = citas_validas(p.citas)
        if citas and _valida(p):
            test.append(_baraja(p.model_copy(update={"citas": citas})))
        else:
            motivo = "opciones no válidas" if citas else "sin cita válida"
            descartes.append(f"pregunta con {motivo}: {p.pregunta}")
    if test:
        respuestas = _comprobar(
            client, llm, prompt_comprobacion, test, {a.anchor: a for a in todos}
        )
        for p, r in zip(test, respuestas, strict=True):
            if r != p.correcta:
                descartes.append(
                    f"pregunta dudosa (marcada {p.correcta}, comprobada {r}): {p.pregunta}"
                )
        test = [p for p, r in zip(test, respuestas, strict=True) if r == p.correcta]
    if len(esquema) < MIN_PUNTOS or len(test) < MIN_PREGUNTAS:
        raise MaterialError(
            f"solo {len(esquema)} puntos y {len(test)} preguntas válidos. " + "; ".join(descartes)
        )
    return Material(
        clave=fuentes.clave,
        enunciado=enunciado,
        model=model,
        prompt_version=PROMPT_TEMA,
        created_at=datetime.now(UTC),
        parcial=fuentes.parcial,
        normas=[
            NormaUsada(
                id=e.id or "",
                titulo=e.titulo,
                articulos=e.articulos,
                versiones={a.anchor.split("#")[1]: a.version for a in arts},
            )
            for e, arts in textos
        ],
        esquema=esquema,
        test=test,
        descartes=descartes,
    )


def material_path(data_dir: Path, clave: str) -> Path:
    return data_dir / "material" / f"{clave}.json"


def load_material(data_dir: Path, fuentes: FuentesTema) -> Material | None:
    """Material guardado del tema, si usa las mismas normas y artículos que se piden ahora."""
    path = material_path(data_dir, fuentes.clave)
    if not path.exists():
        return None
    material = Material.model_validate_json(path.read_bytes())
    pedidas = {(e.id, e.articulos) for e in fuentes.con_texto}
    return material if pedidas == {(n.id, n.articulos) for n in material.normas} else None


def save_material(data_dir: Path, material: Material) -> None:
    path = material_path(data_dir, material.clave)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(material.model_dump_json(indent=2) + "\n", encoding="utf-8")


def cambios(material: Material, actuales: dict[str, list[Articulo]]) -> list[str]:
    """Artículos citados cuya redacción vigente ya no es la que se usó."""
    citas = [c for p in material.esquema for c in p.citas]
    citas += [c for p in material.test for c in p.citas]
    citados = {c.ancla for c in citas}
    out: list[str] = []
    for norma in material.normas:
        vigentes = {a.anchor: a.version for a in actuales[norma.id]}
        for bloque, version in norma.versiones.items():
            anchor = f"{norma.id}#{bloque}"
            if anchor in citados and vigentes.get(anchor) != version:
                out.append(anchor)
    return out
