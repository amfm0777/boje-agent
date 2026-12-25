"""Datos de una convocatoria de oposición: extracción con LLM y verificación.

El LLM solo copia y resume; las fechas las calcula el código. Un dato se publica si su cita
existe en el documento y sus números, fechas y direcciones aparecen en los párrafos citados.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, Field

from boeclaro.agent.calendario import Festivos, Unidad, fin_de_plazo, siguiente_habil
from boeclaro.agent.models import Document
from boeclaro.agent.summarize import estimate_tokens, render_paragraphs
from boeclaro.agent.summary_models import Cita, _Strict
from boeclaro.agent.temario import Tema, extract_temario, rango_temario
from boeclaro.agent.verify import normalize, verify_citation
from boeclaro.config import LlmConfig
from boeclaro.llm.ask import ask_json
from boeclaro.llm.base import LlmClient, LlmError

PROMPT_OPOSICION = "oposicion-v1"
MESES = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()
_PALABRAS = {
    w: n
    for n, words in enumerate(
        "cero|un una uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|"
        "quince|dieciséis|diecisiete|dieciocho|diecinueve|veinte|veintiuno|veintidós|veintitrés|"
        "veinticuatro|veinticinco|veintiséis|veintisiete|veintiocho|veintinueve|treinta".split("|")
    )
    for w in words.split()
} | {"cuarenta": 40, "cincuenta": 50, "sesenta": 60, "noventa": 90, "cien": 100}
_NUMERO = re.compile(r"(?<![\w.,])(\d{1,3}(?:\.\d{3})+|\d+)(,\d+)?")


class DatoTexto(_Strict):
    valor: str
    citas: list[Cita]


class Sistema(_Strict):
    valor: Literal["oposicion", "concurso-oposicion"]
    citas: list[Cita]


class Plaza(_Strict):
    turno: Literal["libre", "interna", "discapacidad"]
    numero: int
    citas: list[Cita]


class Tasa(_Strict):
    turno: str
    importe: float
    moneda: str
    citas: list[Cita]


class Requisito(_Strict):
    grupo: Literal["general", "titulacion", "promocion_interna"]
    texto: str
    citas: list[Cita]


class Ejercicio(_Strict):
    numero: int
    turnos: list[Literal["libre", "interna"]]
    descripcion: str
    duracion: str | None
    nota_maxima: float | None
    nota_minima: float | None
    citas: list[Cita]


class PlazoHito(_Strict):
    cantidad: int
    unidad: Unidad
    desde: Literal["publicacion_boe", "publicacion_boja", "otro"]
    es_maximo: bool


TipoHito = Literal["solicitud", "examen", "otro"]


class Hito(_Strict):
    que: str
    tipo: TipoHito
    fecha: str | None = Field(description="AAAA-MM-DD solo si el texto da la fecha; si no, null")
    plazo: PlazoHito | None
    citas: list[Cita]


class Inscripcion(_Strict):
    url: str | None
    instrucciones: str
    citas: list[Cita]


class BasesExternas(_Strict):
    boletin: str
    numero: str
    fecha: str | None = Field(description="AAAA-MM-DD o null")
    citas: list[Cita]


class DatosOposicion(_Strict):
    denominacion: DatoTexto
    organismo: DatoTexto
    sistema: Sistema
    plazas: list[Plaza]
    tasas: list[Tasa]
    requisitos: list[Requisito]
    ejercicios: list[Ejercicio]
    hitos: list[Hito]
    inscripcion: Inscripcion
    bases_externas: list[BasesExternas]


class HitoResuelto(BaseModel):
    que: str
    tipo: TipoHito
    estado: Literal["confirmado", "estimado", "pendiente"]
    fecha: date | None
    es_maximo: bool = False
    citas: list[Cita] = Field(default_factory=list)


class Oposicion(BaseModel):
    """Lo que se guarda y se publica."""

    doc_id: str
    model: str
    prompt_version: str
    created_at: datetime
    fecha_publicacion: date | None
    datos: DatosOposicion
    hitos: list[HitoResuelto]
    temas: list[Tema]
    descartes: list[str]


def numeros(text: str) -> set[float]:
    """Números del texto, en cifra («1.250,50») o en palabra («veinte»)."""
    found = {
        float(m.group(1).replace(".", "") + (m.group(2) or "").replace(",", "."))
        for m in _NUMERO.finditer(text)
    }
    return found | {float(_PALABRAS[w]) for w in re.findall(r"\w+", text.lower()) if w in _PALABRAS}


def _cifras(text: str) -> set[float]:
    return numeros(re.sub(r"[^\W\d_]+", " ", text))


def fecha_en(value: str, text: str) -> bool:
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return False
    return f"{day.day} de {MESES[day.month - 1]} de {day.year}" in normalize(text)


class ConCitas(Protocol):
    citas: list[Cita]


class _Verificador:
    def __init__(self, document: Document) -> None:
        self.paragraphs = {p.anchor: p for p in document.paragraphs}
        self.descartes: list[str] = []

    def citado(self, item: ConCitas, nombre: str) -> str | None:
        """Deja en ``item`` solo las citas válidas y devuelve el texto de sus párrafos."""
        item.citas = [c for c in item.citas if verify_citation(c, self.paragraphs).valid]
        if not item.citas:
            self.descartes.append(f"{nombre}: sin cita válida")
            return None
        return "\n".join(self.paragraphs[c.ancla.strip()].text for c in item.citas)

    def cifras(self, item: ConCitas, nombre: str, esperadas: set[float]) -> bool:
        text = self.citado(item, nombre)
        if text is None:
            return False
        if faltan := esperadas - numeros(text):
            self.descartes.append(f"{nombre}: {sorted(faltan)} no aparece en lo citado")
            return False
        return True


def verificar(datos: DatosOposicion, document: Document) -> tuple[DatosOposicion, list[str]]:
    """Copia de ``datos`` sin lo que no se puede comprobar, y la lista de descartes."""
    datos = datos.model_copy(deep=True)
    v = _Verificador(document)
    for nombre, dato in (("denominación", datos.denominacion), ("organismo", datos.organismo)):
        if v.citado(dato, nombre) is None:
            dato.valor = ""
    v.citado(datos.sistema, "sistema")
    datos.plazas = [p for p in datos.plazas if v.cifras(p, f"plazas {p.turno}", {p.numero})]
    datos.tasas = [t for t in datos.tasas if v.cifras(t, f"tasa {t.turno}", {t.importe})]
    datos.requisitos = [
        r for r in datos.requisitos if v.cifras(r, f"requisito «{r.texto[:60]}»", _cifras(r.texto))
    ]
    ejercicios = []
    for e in datos.ejercicios:
        nombre = f"ejercicio {e.numero}"
        if not v.cifras(e, nombre, _cifras(e.descripcion)):
            continue
        citado = numeros("\n".join(v.paragraphs[c.ancla.strip()].text for c in e.citas))
        if e.duracion and not numeros(e.duracion) <= citado:
            v.descartes.append(f"{nombre}: duración «{e.duracion}» no aparece en lo citado")
            e.duracion = None
        if e.nota_maxima is not None and e.nota_maxima not in citado:
            v.descartes.append(f"{nombre}: nota máxima {e.nota_maxima} no aparece en lo citado")
            e.nota_maxima = None
        if e.nota_minima is not None and e.nota_minima not in citado:
            v.descartes.append(f"{nombre}: nota mínima {e.nota_minima} no aparece en lo citado")
            e.nota_minima = None
        ejercicios.append(e)
    datos.ejercicios = ejercicios
    hitos = []
    for h in datos.hitos:
        nombre = f"hito «{h.que[:60]}»"
        text = v.citado(h, nombre)
        if text is None:
            continue
        if h.fecha and not fecha_en(h.fecha, text):
            v.descartes.append(f"{nombre}: la fecha {h.fecha} no aparece en lo citado")
            h.fecha = None
        if h.plazo and h.plazo.cantidad not in numeros(text):
            v.descartes.append(f"{nombre}: el plazo {h.plazo.cantidad} no aparece en lo citado")
            h.plazo = None
        hitos.append(h)
    datos.hitos = hitos
    ins = datos.inscripcion
    text = v.citado(ins, "inscripción")
    if text is None:
        ins.url, ins.instrucciones = None, ""
    elif ins.url:
        bare = re.sub(r"^https?://", "", ins.url.strip()).rstrip("/")
        if bare and bare.lower() in re.sub(r"\s+", "", text).lower():
            ins.url = f"https://{bare}"
        else:
            v.descartes.append(f"inscripción: la dirección {ins.url} no aparece en lo citado")
            ins.url = None
    bases = []
    for b in datos.bases_externas:
        nombre = f"bases en {b.boletin} {b.numero}"
        if b.numero and document.id.endswith(f"-{b.numero}"):
            v.descartes.append(f"{nombre}: es este mismo documento")
            continue
        if not v.cifras(b, nombre, _cifras(b.numero)):
            continue
        citado_bases = "\n".join(v.paragraphs[c.ancla.strip()].text for c in b.citas)
        if b.fecha and not fecha_en(b.fecha, citado_bases):
            v.descartes.append(f"{nombre}: la fecha {b.fecha} no aparece en lo citado")
            b.fecha = None
        bases.append(b)
    datos.bases_externas = bases
    return datos, v.descartes


def fecha_publicacion(document: Document) -> date | None:
    """Fecha del boletín según la URL del PDF; el BOJA no la lleva."""
    match = re.search(r"/dias/(\d{4})/(\d{2})/(\d{2})/", document.url or "")
    return date(*map(int, match.groups())) if match else None


def resolver_hitos(
    hitos: list[Hito], doc_id: str, publicacion: date | None, festivos: Festivos
) -> list[HitoResuelto]:
    origen = "publicacion_boja" if doc_id.startswith("BOJA") else "publicacion_boe"
    out: list[HitoResuelto] = []
    if publicacion:
        out.append(
            HitoResuelto(
                que="Publicación de la convocatoria",
                tipo="otro",
                estado="confirmado",
                fecha=publicacion,
            )
        )
    for h in hitos:
        fecha = date.fromisoformat(h.fecha) if h.fecha else None
        estado: Literal["confirmado", "estimado", "pendiente"] = (
            "confirmado" if fecha else "pendiente"
        )
        if fecha is None and h.plazo and h.plazo.desde == origen and publicacion:
            fecha = fin_de_plazo(publicacion, h.plazo.cantidad, h.plazo.unidad, festivos)
            if fecha and h.tipo == "solicitud":
                fecha = siguiente_habil(fecha, festivos)
            estado = "estimado" if fecha else "pendiente"
        out.append(
            HitoResuelto(
                que=h.que,
                tipo=h.tipo,
                estado=estado,
                fecha=fecha,
                es_maximo=bool(h.plazo and h.plazo.es_maximo),
                citas=h.citas,
            )
        )
    # Con fecha, en orden; los pendientes, al final en el orden del documento.
    return sorted(out, key=lambda h: h.fecha or date.max)


def construir(
    datos: DatosOposicion,
    document: Document,
    *,
    model: str,
    festivos: Festivos,
    publicacion: date | None = None,
) -> Oposicion:
    limpios, descartes = verificar(datos, document)
    publicacion = publicacion or fecha_publicacion(document)
    return Oposicion(
        doc_id=document.id,
        model=model,
        prompt_version=PROMPT_OPOSICION,
        created_at=datetime.now(UTC),
        fecha_publicacion=publicacion,
        datos=limpios,
        hitos=resolver_hitos(limpios.hitos, document.id, publicacion, festivos),
        temas=extract_temario(document),
        descartes=descartes,
    )


def extraer_datos(
    client: LlmClient, llm: LlmConfig, prompt: str, document: Document
) -> tuple[DatosOposicion, str]:
    """Rellena los datos con el LLM; el temario no se envía."""
    paras = document.paragraphs
    if rango := rango_temario(document):
        paras = paras[: rango[0]] + paras[rango[1] :]
    user = f"Identificador: {document.id}\n\nTexto:\n{render_paragraphs(paras)}"
    if estimate_tokens(user) > llm.max_input_tokens:
        raise LlmError(f"{document.id}: las bases superan llm.max_input_tokens")
    return ask_json(
        client, system=prompt, user=user, schema=DatosOposicion, max_attempts=llm.max_attempts
    )
