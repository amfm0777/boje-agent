"""Modo root: rastreo BFS limitado, respetuoso y reanudable.

- Solo se siguen páginas HTML dentro de ``max_depth``, del mismo dominio si
  ``same_domain_only`` y, si se indica, bajo un prefijo (``scope``).
- ``allow_patterns`` decide qué PDF se recogen; ``deny_patterns`` excluye páginas y PDF.
- robots.txt y el límite de velocidad los aplica el :class:`Fetcher`.
- La frontera se guarda en JSON tras cada página: si el proceso se corta, la
  siguiente ejecución continúa donde se quedó. Al terminar se borra.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from boeclaro.agent.discover import Discovered, title_from_context
from boeclaro.agent.discover.links import (
    extract_links_with_context,
    is_pdf_url,
    matches_any,
)
from boeclaro.agent.fetch import Fetcher, FetchError
from boeclaro.config import CrawlConfig

log = logging.getLogger(__name__)

DEFAULT_MAX_PAGES = 500


@dataclass
class Frontier:
    """Estado del rastreo: cola pendiente (url, profundidad) y URLs ya vistas."""

    roots: list[str]
    pending: list[tuple[str, int]] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    pages: int = 0

    @classmethod
    def start(cls, roots: list[str]) -> Frontier:
        return cls(roots=roots, pending=[(url, 0) for url in roots], seen=set(roots))

    def to_json(self) -> dict[str, object]:
        return {
            "roots": self.roots,
            "pending": [[url, depth] for url, depth in self.pending],
            "seen": sorted(self.seen),
            "pages": self.pages,
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Frontier:
        roots = data.get("roots")
        pending = data.get("pending")
        seen = data.get("seen")
        pages = data.get("pages", 0)
        if not (
            isinstance(roots, list)
            and isinstance(pending, list)
            and isinstance(seen, list)
            and isinstance(pages, int)
        ):
            raise ValueError("Frontera de rastreo con formato inválido")
        return cls(
            roots=[str(url) for url in roots],
            pending=[(str(url), int(depth)) for url, depth in pending],
            seen={str(url) for url in seen},
            pages=pages,
        )


class FrontierStore:
    """Persistencia de la frontera en ``<storage>/crawl/<clave>.json``."""

    def __init__(self, root: Path) -> None:
        self.dir = root / "crawl"

    def _path(self, key: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in key)
        return self.dir / f"{safe}.json"

    def load(self, key: str) -> Frontier | None:
        path = self._path(key)
        if not path.exists():
            return None
        return Frontier.from_json(json.loads(path.read_text(encoding="utf-8")))

    def save(self, key: str, frontier: Frontier) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(frontier.to_json(), ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def clear(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class RootCrawler:
    def __init__(
        self,
        fetcher: Fetcher,
        crawl: CrawlConfig,
        source_id: str,
        store: FrontierStore | None = None,
        *,
        scope: str | None = None,
        max_pages: int = DEFAULT_MAX_PAGES,
        accept_pdf: Callable[[str], bool] | None = None,
    ) -> None:
        self.fetcher = fetcher
        self.crawl = crawl
        self.source_id = source_id
        self.store = store
        self.scope = scope
        self.max_pages = max_pages
        self.accept_pdf = accept_pdf

    def _same_site(self, url: str, roots: list[str]) -> bool:
        host = urlparse(url).netloc.lower()
        return any(urlparse(root).netloc.lower() == host for root in roots)

    def _in_scope(self, url: str) -> bool:
        if self.scope is None:
            return True
        # http/https y mayúsculas en el host no cambian el ámbito
        a, b = urlparse(url), urlparse(self.scope)
        return a.netloc.lower() == b.netloc.lower() and a.path.startswith(b.path)

    def _wanted_pdf(self, url: str) -> bool:
        allow = self.crawl.allow_patterns
        if allow and not matches_any(allow, url):
            return False
        return self.accept_pdf is None or self.accept_pdf(url)

    def run(self, roots: list[str], key: str, *, fresh: bool = False) -> Iterator[Discovered]:
        """Recorre en anchura y va entregando los PDF encontrados."""
        frontier = None if fresh or self.store is None else self.store.load(key)
        if frontier is not None and frontier.roots == roots:
            log.info("Reanudando rastreo %s: %d páginas pendientes", key, len(frontier.pending))
        else:
            frontier = Frontier.start(roots)

        fetched = 0  # el límite es por ejecución; frontier.pages acumula el total
        while frontier.pending and fetched < self.max_pages:
            url, depth = frontier.pending.pop(0)
            fetched += 1
            try:
                page = self.fetcher.fetch_page(url)
            except FetchError as exc:
                log.warning("Se omite %s: %s", url, exc)
                page = None
            frontier.pages += 1
            if page is not None and "html" in page.content_type.lower():
                for link, context in extract_links_with_context(page.text, page.url):
                    if link in frontier.seen or matches_any(self.crawl.deny_patterns, link):
                        continue
                    if self.crawl.same_domain_only and not self._same_site(link, roots):
                        continue
                    frontier.seen.add(link)
                    if is_pdf_url(link):
                        if self._wanted_pdf(link):
                            yield Discovered(
                                url=link,
                                source_id=self.source_id,
                                title=title_from_context(context),
                                context=context or None,
                            )
                    elif depth + 1 <= self.crawl.max_depth and self._in_scope(link):
                        frontier.pending.append((link, depth + 1))
            if self.store is not None:
                self.store.save(key, frontier)

        if frontier.pending:
            log.warning(
                "Rastreo %s detenido en max_pages=%d con %d páginas pendientes",
                key,
                self.max_pages,
                len(frontier.pending),
            )
        elif self.store is not None:
            self.store.clear(key)
