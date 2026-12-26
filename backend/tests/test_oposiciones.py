"""Oposiciones: detección, temario, plazos, verificación, normas, material y exportación."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from typer.testing import CliRunner

from boeclaro import cli, cli_oposiciones
from boeclaro.agent.calendario import fin_de_plazo, load_festivos, siguiente_habil
from boeclaro.agent.ingest import ingest_file, process_pdf
from boeclaro.agent.material import (
    FuentesError,
    MaterialError,
    cambios,
    generar,
    load_material,
    save_material,
)
from boeclaro.agent.models import Document, Paragraph
from boeclaro.agent.normas import (
    Enlace,
    FuentesTema,
    Norma,
    TablaNormas,
    buscar_norma,
    comprobar_titulo,
    fuentes,
    load_tabla,
    numero_articulo,
    parse_norma,
    referencias,
    seleccionar,
)
from boeclaro.agent.oposicion import DatosOposicion, construir, extraer_datos, numeros
from boeclaro.agent.temario import TemarioError, es_oposicion, extract_temario
from boeclaro.config import LlmConfig
from boeclaro.export_web import actualizar_material, export
from boeclaro.llm.ask import load_prompt
from boeclaro.llm.base import ChatMessage, LlmReply
from boeclaro.storage import LocalStore

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
FIXTURES = Path(__file__).parent / "fixtures"
MARINA = "BOE-A-2026-26057"
URL = f"https://www.boe.es/boe/dias/2026/12/11/pdfs/{MARINA}.pdf"
FESTIVOS = load_festivos(DATA / "festivos.yaml")
LLM = LlmConfig(provider="anthropic", model="falso")
OPOSICIONES = {MARINA, "BOE-A-2026-26063", "BOE-A-2026-25329"}


@cache
def marina() -> Document:
    pdf = (FIXTURES / f"{MARINA}.pdf").read_bytes()
    return process_pdf(pdf, name=f"{MARINA}.pdf", url=URL)


def doc(*textos: str, doc_id: str = "BOE-A-2026-1", url: str | None = URL) -> Document:
    return Document(
        id=doc_id,
        source_id=None,
        url=url,
        sha256="0" * 64,
        pages=1,
        fetched_at=datetime(2026, 12, 12, tzinfo=UTC),
        paragraphs=[
            Paragraph(
                anchor=f"{doc_id}#p1-{i}",
                doc_id=doc_id,
                page=1,
                ord=i,
                heading_path=[],
                text=t,
                char_start=0,
                char_end=len(t),
                boxes=[],
            )
            for i, t in enumerate(textos, start=1)
        ],
    )


class FakeLlm:
    model = "falso"

    def __init__(self, *replies: str) -> None:
        self.replies = list(replies)
        self.users: list[str] = []

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        self.users.append(messages[-1].content)
        return LlmReply(text=self.replies.pop(0), model=self.model)


class FakeFetcher:
    def __init__(self, reply: Callable[[str], str]) -> None:
        self.reply = reply

    def fetch_page(self, url: str, accept: str = "") -> Any:
        return type("Page", (), {"text": self.reply(url)})()


# ---------- Detección y temario ----------


def publicados() -> list[Path]:
    # Los 18 documentos publicados al diseñar la función (hasta el 23-12-2026).
    return [
        p
        for p in sorted((ROOT / "web/public/data/docs").glob("*.json"))
        if p.stem <= "BOE-A-2026-26919" or "BOJA26-238" <= p.stem <= "BOJA26-246-00004-16971"
    ]


@pytest.mark.parametrize("path", publicados(), ids=lambda p: p.stem)
def test_detecta_solo_las_oposiciones(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    document = doc(*[p["text"] for p in data["paragraphs"]], doc_id=data["id"])
    assert es_oposicion(document) == (data["id"] in OPOSICIONES)


def test_nombramiento_por_concurso_oposicion_no_es_convocatoria() -> None:
    title = (
        "Resolución de 1 de diciembre de 2026 por la que se nombra personal funcionario de la "
        "convocatoria de dos plazas"
    )
    assert not es_oposicion(doc(title, "Dos plazas por el sistema de concurso-oposición."))


def test_temario_de_marina_civil_completo() -> None:
    temas = extract_temario(marina())
    por_bloque = {o: [t for t in temas if t.bloque_ord == o] for o in (1, 2)}
    assert [t.numero for t in por_bloque[1]] == list(range(1, 18))
    assert [t.numero for t in por_bloque[2]] == list(range(1, 102))
    assert por_bloque[1][0].bloque.startswith("Materias comunes")
    assert por_bloque[2][0].bloque == "Materias específicas"
    noveno = por_bloque[2][8]
    assert noveno.codigo == "2-9"
    assert noveno.texto.startswith(
        "Estructura y competencias de la Administración marítima (1): Real Decreto 253/2024"
    )


@pytest.mark.parametrize("ultimo", ["4. Tema cuatro.", "1. Otra vez el uno."])
def test_temario_con_numeracion_rota_es_un_error(ultimo: str) -> None:
    with pytest.raises(TemarioError):
        extract_temario(doc("Programa", "1. Tema uno.", "2. Tema dos.", ultimo))


def test_sin_programa_no_hay_temario() -> None:
    assert extract_temario(doc("1. Base primera.")) == []


# ---------- Calendario ----------


def test_plazos() -> None:
    publicada = date(2026, 12, 11)
    assert fin_de_plazo(publicada, 20, "dias_habiles", FESTIVOS) == date(2027, 1, 13)
    assert fin_de_plazo(publicada, 4, "meses", FESTIVOS) == date(2027, 4, 11)
    assert fin_de_plazo(date(2027, 1, 31), 1, "meses", FESTIVOS) == date(2027, 2, 28)
    assert fin_de_plazo(publicada, 1, "anios", FESTIVOS) == date(2027, 12, 11)
    assert siguiente_habil(date(2027, 4, 11), FESTIVOS) == date(2027, 4, 12)


def test_sin_festivos_del_anio_no_se_calcula() -> None:
    assert fin_de_plazo(date(2027, 12, 20), 20, "dias_habiles", FESTIVOS) is None


# ---------- Datos y verificación ----------


def cita(document: Document, contiene: str) -> dict[str, str]:
    para = next(p for p in document.paragraphs if contiene in p.text)
    return {"ancla": para.anchor, "quote": contiene}


def datos_marina(**overrides: Any) -> dict[str, Any]:
    d = marina()
    plazas = cita(d, "se convoca proceso selectivo para cubrir 25 plazas de acceso libre")
    plazo = cita(d, "veinte días hábiles contados a partir del día siguiente")
    datos: dict[str, Any] = {
        "denominacion": {"valor": "Cuerpo Especial Facultativo de Marina Civil", "citas": [plazas]},
        "organismo": {"valor": "Ministerio", "citas": [plazas]},
        "sistema": {"valor": "oposicion", "citas": [plazas]},
        "plazas": [
            {"turno": "libre", "numero": 25, "citas": [plazas]},
            {"turno": "interna", "numero": 7, "citas": [plazas]},
        ],
        "tasas": [
            {
                "turno": "libre",
                "importe": 31.10,
                "moneda": "EUR",
                "citas": [cita(d, "será de 31,10 euros")],
            }
        ],
        "requisitos": [
            {
                "grupo": "general",
                "texto": "Inventado",
                "citas": [{"ancla": f"{MARINA}#p99-1", "quote": "nada"}],
            },
            {
                "grupo": "general",
                "texto": "Tener 16 años cumplidos.",
                "citas": [cita(d, "Tener cumplidos dieciséis años")],
            },
        ],
        "ejercicios": [
            {
                "numero": 1,
                "turnos": ["libre"],
                "descripcion": "Test",
                "duracion": "3 horas",
                "nota_maxima": 99,
                "nota_minima": None,
                "citas": [
                    cita(d, "El tiempo para la realización de este ejercicio será de 3 horas")
                ],
            }
        ],
        "hitos": [
            {
                "que": "Fin del plazo de solicitud",
                "tipo": "solicitud",
                "fecha": None,
                "plazo": {
                    "cantidad": 20,
                    "unidad": "dias_habiles",
                    "desde": "publicacion_boe",
                    "es_maximo": False,
                },
                "citas": [plazo],
            },
            {
                "que": "Examen",
                "tipo": "examen",
                "fecha": "2027-03-01",
                "plazo": None,
                "citas": [cita(d, "El primer ejercicio de la fase de oposición tendrá que")],
            },
        ],
        "inscripcion": {
            "url": "ips.redsara.es/IPSC/secure/buscarConvocatorias",
            "instrucciones": "Modelo 790",
            "citas": [cita(d, "ips.redsara.es/IPSC/secure/buscarConvocatorias")],
        },
        "bases_externas": [],
    }
    return datos | overrides


def test_solo_queda_lo_comprobable() -> None:
    op = construir(
        DatosOposicion.model_validate(datos_marina()), marina(), model="m", festivos=FESTIVOS
    )
    assert [(p.turno, p.numero) for p in op.datos.plazas] == [("libre", 25)]
    assert op.datos.tasas[0].importe == 31.10
    assert [r.texto for r in op.datos.requisitos] == ["Tener 16 años cumplidos."]
    assert op.datos.ejercicios[0].duracion == "3 horas"
    assert op.datos.ejercicios[0].nota_maxima is None
    assert op.datos.inscripcion.url == "https://ips.redsara.es/IPSC/secure/buscarConvocatorias"
    assert [(h.que, h.estado, h.fecha) for h in op.hitos] == [
        ("Publicación de la convocatoria", "confirmado", date(2026, 12, 11)),
        ("Fin del plazo de solicitud", "estimado", date(2027, 1, 13)),
        ("Examen", "pendiente", None),  # la fecha inventada se descarta
    ]
    assert len(op.temas) == 118
    assert len(op.descartes) == 4


def test_url_inventada_se_descarta() -> None:
    ins = datos_marina()["inscripcion"] | {"url": "https://inscripciones.example.com"}
    datos = DatosOposicion.model_validate(datos_marina(inscripcion=ins))
    op = construir(datos, marina(), model="m", festivos=FESTIVOS)
    assert op.datos.inscripcion.url is None
    assert op.datos.inscripcion.instrucciones == "Modelo 790"


def test_el_propio_documento_no_es_una_base_externa() -> None:
    propia = {
        "boletin": "BOE",
        "numero": "26057",
        "fecha": None,
        "citas": [cita(marina(), "26057")],
    }
    datos = DatosOposicion.model_validate(datos_marina(bases_externas=[propia]))
    assert construir(datos, marina(), model="m", festivos=FESTIVOS).datos.bases_externas == []


def test_numeros_en_cifra_y_palabra() -> None:
    assert numeros("1.250,50 euros y veinte días del subgrupo A2") == {1250.5, 20.0}


def test_el_temario_no_se_envia_y_se_reintenta() -> None:
    llm = FakeLlm("{}", json.dumps(datos_marina()))
    datos, model = extraer_datos(llm, LLM, "prompt", marina())
    assert model == "falso" and datos.plazas[0].numero == 25
    assert "veinte días hábiles" in llm.users[0]
    assert "Convenio Internacional para prevenir la contaminación" not in llm.users[0]
    assert "no cumple el esquema" in llm.users[1]


def test_prompts_de_la_plantilla() -> None:
    plantilla = DATA / "plantillas" / "oposicion.md"
    for name in ("oposicion-v1", "tema-v1", "comprobacion-v1"):
        assert len(load_prompt(plantilla, name)) > 200
    with pytest.raises(ValueError, match="no contiene"):
        load_prompt(plantilla, "otro")


# ---------- Normas ----------


def test_referencias_y_enlaces_europeos() -> None:
    texto = (
        "Real Decreto 36/2014, de 24 de enero. Orden FOM/2472/2006. Reglamento (CE) 789/2004. "
        "Reglamento (UE) 2015/757. Reglamento (CEE) 3577/92. Real Decreto 36/2014."
    )
    assert referencias(texto) == ["Real Decreto 36/2014", "Orden FOM/2472/2006"]
    fts = fuentes(texto, TablaNormas(normas={"Real Decreto 36/2014": Norma(id="BOE-A-2014-1687")}))
    assert [e.url for e in fts.enlaces] == [
        "https://www.boe.es/buscar/act.php?id=BOE-A-2014-1687",
        None,
        "https://eur-lex.europa.eu/eli/reg/2004/789/oj",
        "https://eur-lex.europa.eu/eli/reg/2015/757/oj",
        "https://eur-lex.europa.eu/eli/reg/1992/3577/oj",
    ]
    assert fts.parcial


def test_tabla_cubre_los_temas_comunes_de_marina_civil() -> None:
    tabla = load_tabla(DATA)
    claves = [fuentes(t.texto, tabla).clave for t in extract_temario(marina())[:17]]
    assert claves == [c.clave for c in tabla.claves]


def test_acota_los_articulos_que_pide_cada_tema() -> None:
    tabla = load_tabla(DATA)
    acotadas = [
        {e.ref: e.articulos for e in fuentes(t.texto, tabla).enlaces if e.articulos}
        for t in extract_temario(marina())[17:]
    ]
    assert acotadas[1] == {"Ley 14/2014": "56-64,78-107,145-187"}
    assert acotadas[9] == {"Real Decreto Legislativo 2/2011": "267-277"}
    assert fuentes(extract_temario(marina())[26].texto, tabla).parcial  # Plan Nacional
    # Cada acotación se aplica a un solo tema y con todas sus leyes.
    esperadas = [{r.ref: r.articulos for r in a.normas} for a in tabla.acotaciones]
    assert sorted(map(str, filter(None, acotadas))) == sorted(map(str, esperadas))


def test_busca_solo_la_norma_estatal() -> None:
    items = [
        {
            "identificador": "A",
            "titulo": "Ley 14/2014, de 29 de diciembre",
            "ambito": {"codigo": "2"},
        },
        {
            "identificador": "B",
            "titulo": "Real Decreto 14/2014, de 1 de enero",
            "ambito": {"codigo": "1"},
        },
        {"identificador": "C", "titulo": "Ley 14/2014, de 24 de julio", "ambito": {"codigo": "1"}},
    ]
    fetcher: Any = FakeFetcher(lambda _: json.dumps({"data": items}))
    assert buscar_norma(fetcher, "Ley 14/2014").id == "C"
    vacio: Any = FakeFetcher(lambda _: '{"data": ""}')
    assert buscar_norma(vacio, "Orden FOM/1/2006").id is None


def test_titulo_que_no_coincide_es_un_error() -> None:
    fetcher: Any = FakeFetcher(lambda _: "<r><titulo>Otra ley.</titulo></r>")
    with pytest.raises(ValueError, match="Otra ley"):
        comprobar_titulo(fetcher, Norma(id="BOE-A-1978-31229", titulo="Constitución Española."))


NORMA = """<response><texto>
<bloque id="ti" tipo="encabezado" titulo="TÍTULO I"><version fecha_vigencia="20200101"/></bloque>
<bloque id="a1" tipo="precepto" titulo="Artículo 1">
  <version fecha_publicacion="20200101" fecha_vigencia="20200101"><p>Texto viejo.</p></version>
  <version fecha_publicacion="20210101" fecha_vigencia="20210101"><p>Artículo 1</p>
    <p>El plazo será de diez días.</p><blockquote><p>Nota</p></blockquote></version>
  <version fecha_publicacion="20260101" fecha_vigencia="20990101"><p>Futuro.</p></version>
</bloque>
<bloque id="a2" tipo="precepto" titulo="Artículo 2">
  <version fecha_vigencia="20200101"><p>Segundo artículo.</p></version></bloque>
</texto></response>"""


def test_redaccion_vigente_y_seleccion() -> None:
    arts = parse_norma(NORMA, "L", date(2026, 12, 25))
    assert [(a.anchor, a.numero, a.version) for a in arts] == [
        ("L#a1", 1, "20210101"),
        ("L#a2", 2, "20200101"),
    ]
    assert arts[0].texto == "Artículo 1\nEl plazo será de diez días."
    assert [a.numero for a in seleccionar(arts, "2-5")] == [2]
    assert seleccionar(arts, None) == arts


@pytest.mark.parametrize(
    ("titulo", "numero"),
    [
        ("Artículo 12", 12),
        ("Artículo 28 ter", 28),
        ("Artículo primero", 1),
        ("Artículo séptimo", 7),
        ("Artículo dieciséis", 16),
        ("Artículo veintidós", 22),
        ("Artículo treinta y uno", 31),
        ("Artículo cuarenta siete", 47),  # errata del BOE en la ley de 1954
        ("Artículo cincuenta y ocho", 58),
        ("Artículo ciento uno", 101),
        ("Disposición adicional primera", None),
    ],
)
def test_numero_de_articulo_en_cifra_o_en_letra(titulo: str, numero: int | None) -> None:
    assert numero_articulo(titulo) == numero


# ---------- Material ----------

FUENTES = FuentesTema(
    clave="acto", enlaces=[Enlace(ref="Ley", titulo="Ley", url="u", id="L")], parcial=False
)


def tema_json(malas: int = 0) -> str:
    buena = [{"ancla": "L#a1", "quote": "El plazo será de diez días"}]
    mala = [{"ancla": "L#a1", "quote": "Esto no lo dice ningún artículo de la norma citada"}]
    return json.dumps(
        {
            "esquema": [{"titulo": f"P{i}", "texto": "t", "citas": buena} for i in range(6)],
            "test": [
                {
                    "pregunta": f"¿Plazo {i}?",
                    "opciones": ["diez", "once", "doce", "trece"],
                    "correcta": 0,
                    "explicacion": "Artículo 1.",
                    "citas": mala if i < malas else buena,
                }
                for i in range(8)
            ],
        }
    )


class Resuelve(FakeLlm):
    """Primera llamada: el tema. Segunda: contesta bien salvo las ``fallos`` primeras."""

    def __init__(self, tema: str, fallos: int) -> None:
        super().__init__(tema)
        self.fallos = fallos

    def complete_json(
        self, *, system: str, messages: list[ChatMessage], schema: type[BaseModel]
    ) -> LlmReply:
        if self.replies:
            return super().complete_json(system=system, messages=messages, schema=schema)
        user = messages[-1].content
        assert "correcta" not in user and "Artículo 1." not in user  # sin solución
        lineas = [x.strip() for x in user.splitlines()]
        buenas = [int(x[0]) for x in lineas if x.endswith(") diez")]
        respuestas = [-1 if i < self.fallos else r for i, r in enumerate(buenas)]
        return LlmReply(text=json.dumps({"respuestas": respuestas}), model="falso")


def genera(llm: FakeLlm) -> Any:
    arts = parse_norma(NORMA, "L", date(2026, 12, 25))
    return generar(
        llm,
        LLM,
        prompt="p",
        prompt_comprobacion="c",
        enunciado="El acto",
        fuentes=FUENTES,
        textos=[(FUENTES.enlaces[0], arts)],
    )


def test_material_descarta_citas_falsas_y_respuestas_dudosas(tmp_path: Path) -> None:
    material = genera(Resuelve(tema_json(malas=1), fallos=1))
    assert len(material.esquema) == 6 and len(material.test) == 6
    assert len(material.descartes) == 2
    assert all(p.opciones[p.correcta] == "diez" for p in material.test)

    save_material(tmp_path, material)
    assert load_material(tmp_path, FUENTES) == material
    otros = FUENTES.model_copy(
        update={"enlaces": [FUENTES.enlaces[0].model_copy(update={"articulos": "1"})]}
    )
    assert load_material(tmp_path, otros) is None

    arts = parse_norma(NORMA, "L", date(2026, 12, 25))
    assert cambios(material, {"L": arts}) == []
    arts[0] = arts[0].model_copy(update={"version": "20270101"})
    assert cambios(material, {"L": arts}) == ["L#a1"]


def test_descarta_opciones_en_otro_alfabeto() -> None:
    data = json.loads(tema_json())
    data["test"][0]["opciones"][1] = "१५ días"
    data["esquema"][0]["titulo"] = "1. Plazo"
    material = genera(Resuelve(json.dumps(data), fallos=0))
    assert len(material.test) == 7 and material.esquema[0].titulo == "Plazo"


def test_material_insuficiente_no_se_publica() -> None:
    with pytest.raises(MaterialError, match="4 preguntas"):
        genera(Resuelve(tema_json(), fallos=4))


# ---------- CLI y exportación ----------


def test_cli_y_exportacion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = LocalStore(tmp_path / "store")
    ingest_file(store, FIXTURES / f"{MARINA}.pdf")
    ingest_file(store, FIXTURES / "BOE-A-2026-26020.pdf")
    config = tmp_path / "config.yaml"
    text = (ROOT / "config.example.yaml").read_text(encoding="utf-8")
    store_path = (tmp_path / "store").as_posix()
    config.write_text(text.replace("./data/store", store_path), encoding="utf-8")
    monkeypatch.setattr(cli, "client_factory", lambda _: FakeLlm(json.dumps(datos_marina())))
    args = ["oposicion", "--all", "--fecha-publicacion", "2026-12-11"]
    base = ["--data", str(DATA), "--config", str(config)]
    runner = CliRunner()

    assert runner.invoke(cli.app, [*args, *base]).exit_code != 0  # fecha con varios documentos
    args = ["oposicion", "--doc", MARINA, "--fecha-publicacion", "2026-12-11", *base]
    first = runner.invoke(cli.app, args)
    assert first.exit_code == 0, first.output
    assert "118 temas" in first.output and "descartado: plazas interna" in first.output
    assert "ya procesada" in runner.invoke(cli.app, args).output
    otro = runner.invoke(cli.app, ["oposicion", "--doc", "BOE-A-2026-26020", *base])
    assert "no parece una oposición" in otro.output

    out = tmp_path / "web"
    index = {e["id"]: e for e in export(LocalStore(tmp_path / "store"), out, DATA)}
    assert index["BOE-A-2026-26020"]["oposicion"] is None
    assert index[MARINA]["oposicion"] == {
        "denominacion": "Cuerpo Especial Facultativo de Marina Civil",
        "plazas": 25,
        "fin_solicitud": "2027-01-13",
        "fin_estimado": True,
    }
    payload = json.loads((out / "oposiciones" / f"{MARINA}.json").read_text(encoding="utf-8"))
    assert len(payload["temas"]) == 118 and "descartes" not in payload
    assert payload["temas"][0]["enlaces"][0]["id"] == "BOE-A-1978-31229"


def test_actualizar_material_sin_almacen_no_cambia_lo_publicado(tmp_path: Path) -> None:
    web = tmp_path / "data"
    publicado = ROOT / "web" / "public" / "data"
    for sub in ("oposiciones", "material"):
        shutil.copytree(publicado / sub, web / sub)
    quitado = web / "material" / "constitucion.json"
    original = quitado.read_bytes()
    quitado.unlink()
    assert actualizar_material(web, DATA) > 0
    assert quitado.read_bytes() == original
    ruta = Path("oposiciones") / f"{MARINA}.json"
    antes, despues = (json.loads((d / ruta).read_bytes()) for d in (publicado, web))
    for tema in (*antes["temas"], *despues["temas"]):
        tema.pop("material")  # puede haber material nuevo aún sin exportar
    assert despues == antes


def test_temas_demasiado_largos_no_gastan_el_limite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"  # sin material: todos los temas están por hacer
    shutil.copytree(DATA / "plantillas", data / "plantillas")
    for nombre in ("normas.yaml", "normas_boe.json"):
        shutil.copy(DATA / nombre, data / nombre)
    intentos: list[str] = []

    def falla(*args: Any, enunciado: str, **kwargs: Any) -> Any:
        intentos.append(enunciado)
        raise FuentesError("largo") if len(intentos) <= 3 else MaterialError("pocas")

    monkeypatch.setattr(cli_oposiciones, "generar", falla)
    monkeypatch.setattr(cli_oposiciones, "descargar_norma", lambda *a, **k: [])
    monkeypatch.setattr(cli, "client_factory", lambda _: FakeLlm(""))
    monkeypatch.setenv("CONFIG_PATH", str(ROOT / ".github" / "material-config.yaml"))
    args = ["material", "--doc", MARINA, "--limit", "2", "--data", str(data)]
    web = ROOT / "web" / "public" / "data"
    result = CliRunner().invoke(cli.app, [*args, "--web", str(web)])
    assert result.exit_code == 1 and len(intentos) == 5, result.output


def test_la_cli_arranca_como_modulo() -> None:
    """Así la lanza el contenedor worker; una importación circular la rompería."""
    result = subprocess.run(
        [sys.executable, "-m", "boeclaro.cli", "--help"], capture_output=True, check=False
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
