"""Sumario diario del BOE (API de datos abiertos, verificada en diciembre de 2026).

``GET https://www.boe.es/datosabiertos/api/boe/sumario/AAAAMMDD`` con
``Accept: application/json`` devuelve ``data.sumario.diario[].seccion[].departamento[]``
con ``epigrafe[].item[]`` (o ``item`` directamente). Cada item trae ``identificador``,
``titulo`` y ``url_pdf.texto``. Los días sin boletín responden 404.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from typing import Any

from boeclaro.agent.discover import Discovered
from boeclaro.agent.discover.links import matches_any
from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.config import SourceConfig


def sumario_url(template: str, day: date) -> str:
    return template.replace("{yyyymmdd}", day.strftime("%Y%m%d"))


def _items(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, list):
        for child in node:
            yield from _items(child)
    elif isinstance(node, dict):
        if "identificador" in node and "url_pdf" in node:
            yield node
            return
        for key, child in node.items():
            if key != "sumario_diario":  # el PDF del sumario completo no es una disposición
                yield from _items(child)


def _pdf_url(item: dict[str, Any]) -> str | None:
    value = item.get("url_pdf")
    if isinstance(value, dict):
        value = value.get("texto")
    return value.strip() if isinstance(value, str) and value.strip() else None


def parse_sumario(payload: Any, source_id: str) -> list[Discovered]:
    """Extrae las disposiciones del JSON del sumario, en el orden publicado."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("El sumario del BOE no tiene el campo 'data'")
    sumario = payload["data"].get("sumario")
    if not isinstance(sumario, dict):
        raise ValueError("El sumario del BOE no tiene el campo 'data.sumario'")
    found: list[Discovered] = []
    seen: set[str] = set()
    for item in _items(sumario.get("diario", [])):
        url = _pdf_url(item)
        if url is None or url in seen:
            continue
        seen.add(url)
        title = item.get("titulo")
        found.append(
            Discovered(
                url=url,
                source_id=source_id,
                identifier=str(item["identificador"]),
                title=title if isinstance(title, str) else None,
            )
        )
    return found


def discover_boe(fetcher: Fetcher, source: SourceConfig, day: date) -> list[Discovered]:
    """PDF del BOE de un día; lista vacía si ese día no hay boletín."""
    if source.api is None or source.api.sumario_url is None:
        raise ValueError(f"La fuente '{source.id}' no tiene api.sumario_url")
    url = sumario_url(source.api.sumario_url, day)
    page = fetcher.fetch_page(url, accept="application/json")
    if page is None:
        return []
    try:
        payload = json.loads(page.text)
    except json.JSONDecodeError as exc:
        raise FetchError(f"{url} no devolvió JSON válido: {exc}") from exc
    return [d for d in parse_sumario(payload, source.id) if _allowed(source, d.url)]


def _allowed(source: SourceConfig, url: str) -> bool:
    patterns = source.crawl.allow_patterns
    return (not patterns or matches_any(patterns, url)) and not matches_any(
        source.crawl.deny_patterns, url
    )
