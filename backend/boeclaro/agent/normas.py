"""Normas citadas en un temario: identificador del BOE, enlace y texto consolidado.

``data/normas.yaml`` (a mano) relaciona los temas que no citan norma con las leyes que los
regulan. ``data/normas_boe.json`` (automático, ``boeclaro normas``) guarda lo que devuelve la
API de legislación consolidada: https://www.boe.es/datosabiertos/api/legislacion-consolidada
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from urllib.parse import quote

import yaml
from pydantic import BaseModel, ConfigDict, Field

from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.agent.verify import normalize

API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada"
_REF = re.compile(
    r"\b(Ley Orgánica|Real Decreto Legislativo|Real Decreto-ley|Real Decreto|Ley|Orden)\s+"
    r"((?:[A-Z]{3}/)?\d+/\d{4})\b"
)
_UE = re.compile(r"\bReglamento\s+\((?:UE|CE|CEE)\)\s+(?:n\.?\s?[ºo]\.?\s*)?(\d+)/(\d+)")
_DIRECTIVA = re.compile(r"\bDirectiva\s+(?:\(UE\)\s+)?(\d{4})/(\d+)")
# Partes del tema que no están en la legislación consolidada.
_SIN_TEXTO = re.compile(
    r"\bConvenio\b|\bConvención\b|\bCódigo\b|\bResolución\b|\bOMI\b|\bProtocolo\b|\bPlan Nacional\b"
)

# Las leyes antiguas numeran en letra: «Artículo primero», «Artículo treinta y uno».
_LETRA = {
    palabra: valor
    for palabras, desde, paso in (
        ("primero segundo tercero cuarto quinto sexto septimo octavo noveno decimo", 1, 1),
        ("uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce", 1, 1),
        ("quince dieciseis diecisiete dieciocho diecinueve veinte veintiuno veintidos", 15, 1),
        ("veintitres veinticuatro veinticinco veintiseis veintisiete veintiocho", 23, 1),
        ("veintinueve treinta", 29, 1),
        ("cuarenta cincuenta sesenta setenta ochenta noventa", 40, 10),
        ("cien ciento", 100, 0),
    )
    for valor, palabra in zip(
        (desde + paso * i for i in range(len(palabras.split()))), palabras.split(), strict=True
    )
}


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Norma(_Base):
    """``id`` nulo: se buscó y no está en la legislación consolidada."""

    id: str | None
    titulo: str | None = None


class RefArticulos(_Base):
    ref: str
    articulos: str | None = Field(default=None, pattern=r"^\d+(-\d+)?(,\d+(-\d+)?)*$")


class Externo(_Base):
    titulo: str
    url: str


class Clave(_Base):
    clave: str = Field(pattern=r"^[a-z0-9-]+$")
    patron: str
    normas: list[RefArticulos] = Field(default_factory=list)
    externos: list[Externo] = Field(default_factory=list)
    parcial: bool = False  # parte del tema es doctrina, no norma


class Acotacion(_Base):
    """Artículos que pide un tema que cita la ley pero solo estudia una parte."""

    patron: str
    normas: list[RefArticulos]


class TablaNormas(_Base):
    normas: dict[str, Norma] = Field(default_factory=dict)
    claves: list[Clave] = Field(default_factory=list)
    acotaciones: list[Acotacion] = Field(default_factory=list)


class Enlace(BaseModel):
    ref: str
    titulo: str
    url: str | None
    id: str | None = None
    articulos: str | None = None


class FuentesTema(BaseModel):
    clave: str
    enlaces: list[Enlace]
    parcial: bool

    @property
    def con_texto(self) -> list[Enlace]:
        return [e for e in self.enlaces if e.id]


class Articulo(BaseModel):
    anchor: str
    numero: int | None
    titulo: str
    texto: str
    version: str


def load_tabla(data_dir: Path) -> TablaNormas:
    tabla = TablaNormas.model_validate(
        yaml.safe_load((data_dir / "normas.yaml").read_text(encoding="utf-8"))
    )
    auto = data_dir / "normas_boe.json"
    if auto.exists():
        for ref, norma in json.loads(auto.read_text(encoding="utf-8")).items():
            tabla.normas.setdefault(ref, Norma.model_validate(norma))
    return tabla


def referencias(texto: str) -> list[str]:
    """Normas españolas citadas con su número, sin repetir."""
    return list(dict.fromkeys(f"{m.group(1)} {m.group(2)}" for m in _REF.finditer(texto)))


def _enlaces_ue(texto: str) -> list[Enlace]:
    out: dict[str, Enlace] = {}
    for m in _UE.finditer(texto):
        a, b = m.groups()
        # Desde 2015 el año va delante: (UE) 2015/757; antes, detrás: (CE) 789/2004 o 3577/92.
        year, num = (a, b) if 2015 <= int(a) <= 2100 else (b, a)
        year = f"19{year}" if len(year) == 2 else year
        url = f"https://eur-lex.europa.eu/eli/reg/{year}/{int(num)}/oj"
        out[url] = Enlace(ref=m.group(0), titulo=m.group(0), url=url)
    for m in _DIRECTIVA.finditer(texto):
        url = f"https://eur-lex.europa.eu/eli/dir/{m.group(1)}/{int(m.group(2))}/oj"
        out[url] = Enlace(ref=m.group(0), titulo=m.group(0), url=url)
    return list(out.values())


def _enlace(ref: str, tabla: TablaNormas, articulos: str | None = None) -> Enlace:
    norma = tabla.normas.get(ref)
    if norma is None or norma.id is None:
        return Enlace(ref=ref, titulo=ref, url=None)
    return Enlace(
        ref=ref,
        titulo=norma.titulo or ref,
        url=f"https://www.boe.es/buscar/act.php?id={norma.id}",
        id=norma.id,
        articulos=articulos,
    )


def fuentes(texto: str, tabla: TablaNormas) -> FuentesTema:
    """Enlaces del tema. ``clave`` identifica su material para reutilizarlo."""
    refs = referencias(texto)
    ue = _enlaces_ue(texto)
    if not refs and not ue:
        for c in tabla.claves:
            if re.search(c.patron, texto, re.IGNORECASE):
                enlaces = [_enlace(r.ref, tabla, r.articulos) for r in c.normas]
                enlaces += [Enlace(ref=x.titulo, titulo=x.titulo, url=x.url) for x in c.externos]
                return FuentesTema(
                    clave=c.clave, enlaces=enlaces, parcial=c.parcial or bool(c.externos)
                )
    articulos: dict[str, str | None] = {}
    for a in tabla.acotaciones:
        if re.search(a.patron, texto, re.IGNORECASE):
            articulos = {r.ref: r.articulos for r in a.normas}
            break
    enlaces = [_enlace(r, tabla, articulos.get(r)) for r in refs] + ue
    digest = hashlib.sha256(normalize(texto).encode()).hexdigest()[:12]
    parcial = bool(_SIN_TEXTO.search(texto)) or any(e.id is None for e in enlaces)
    return FuentesTema(clave=f"tema-{digest}", enlaces=enlaces, parcial=parcial)


def buscar_norma(fetcher: Fetcher, ref: str) -> Norma:
    """Busca la norma estatal por número oficial y exige que el título empiece por ``ref``."""
    numero = ref.rsplit(" ", 1)[1]
    query = {
        "query": {
            "query_string": {"query": f'numero_oficial:"{numero}" and ambito@codigo:1'},
        }
    }
    url = f"{API}?query={quote(json.dumps(query))}&limit=50"
    page = fetcher.fetch_page(url, accept="application/json")
    if page is None:
        raise FetchError(f"La API del BOE no responde a la búsqueda de {ref}")
    for item in json.loads(page.text).get("data") or []:
        titulo = " ".join(str(item["titulo"]).split())
        if titulo.lower().startswith(f"{ref.lower()},") and item["ambito"]["codigo"] == "1":
            return Norma(id=item["identificador"], titulo=titulo)
    return Norma(id=None)


def comprobar_titulo(fetcher: Fetcher, norma: Norma) -> None:
    """Error si el título escrito a mano no es el que da el BOE para ese identificador."""
    page = fetcher.fetch_page(f"{API}/id/{norma.id}/metadatos", accept="application/xml")
    titulo = ET.fromstring(page.text).findtext(".//titulo") if page else None
    if normalize(titulo or "") != normalize(norma.titulo or ""):
        raise ValueError(f"{norma.id}: el BOE lo titula «{titulo}», no «{norma.titulo}»")


def numero_articulo(titulo: str) -> int | None:
    """Número de «Artículo 12», «Art. 12» o «Artículo treinta y uno»."""
    match = re.match(r"Art(?:ículo|\.)\s*(.+)", titulo, re.IGNORECASE)
    if not match:
        return None
    if cifra := re.match(r"\d+", match.group(1)):
        return int(cifra.group())
    plano = unicodedata.normalize("NFD", match.group(1).lower())
    total = 0
    for palabra in re.findall(r"[a-z]+", re.sub(r"[\u0300-\u036f]", "", plano)):
        if palabra == "y" and total:
            continue
        if palabra not in _LETRA:
            break
        total += _LETRA[palabra]
    return total or None


def parse_norma(xml: str, norma_id: str, hoy: date) -> list[Articulo]:
    """Artículos y disposiciones en su redacción vigente."""
    limite = hoy.strftime("%Y%m%d")
    out: list[Articulo] = []
    for bloque in ET.fromstring(xml).iter("bloque"):
        if bloque.get("tipo") != "precepto":
            continue
        vigentes = [
            v for v in bloque.findall("version") if (v.get("fecha_vigencia") or "0") <= limite
        ]
        if not vigentes:
            continue
        version = max(
            vigentes,
            key=lambda v: (v.get("fecha_vigencia") or "", v.get("fecha_publicacion") or ""),
        )
        partes = [
            " ".join("".join(el.itertext()).split()) for el in version if el.tag != "blockquote"
        ]
        titulo = " ".join((bloque.get("titulo") or "").split())
        out.append(
            Articulo(
                anchor=f"{norma_id}#{bloque.get('id')}",
                numero=numero_articulo(titulo),
                titulo=titulo,
                texto="\n".join(p for p in partes if p),
                version=version.get("fecha_vigencia") or "",
            )
        )
    return out


def seleccionar(articulos: list[Articulo], rango: str | None) -> list[Articulo]:
    if rango is None:
        return articulos
    numeros: set[int] = set()
    for parte in rango.split(","):
        desde, _, hasta = parte.partition("-")
        numeros |= set(range(int(desde), int(hasta or desde) + 1))
    return [a for a in articulos if a.numero in numeros]


def descargar_norma(
    fetcher: Fetcher, norma_id: str, cache: Path, hoy: date, *, refrescar: bool = False
) -> list[Articulo]:
    """Texto consolidado, con caché local para no repetir peticiones."""
    path = cache / f"{norma_id}.xml"
    if refrescar or not path.exists():
        page = fetcher.fetch_page(f"{API}/id/{norma_id}/texto", accept="application/xml")
        if page is None:
            raise FetchError(f"{norma_id} no está en la legislación consolidada")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page.text, encoding="utf-8")
    return parse_norma(path.read_text(encoding="utf-8"), norma_id, hoy)
