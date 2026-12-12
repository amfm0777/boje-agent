"""Boletín diario del BOJA (estructura verificada en diciembre de 2026).

- ``/boja/AAAAMMDD.html`` es la página del día; enlaza el índice del boletín
  ``AAAA/NNN/`` (y, si los hay, extraordinarios como ``AAAA/NNN/c01/``).
- El índice ``/boja/AAAA/NNN/`` enlaza los PDF de las disposiciones
  (``BOJA26-238-00014-16183-01_00347409.pdf``), el PDF del sumario completo
  (``BOJA26-238-00012_10000757.pdf``) y páginas de sección (``/boja/AAAA/NNN/3``,
  ``s51.html``) con más PDF.
- Los días sin boletín, la página del día responde 404.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import date
from urllib.parse import urljoin, urlparse

from boeclaro.agent.discover import Discovered
from boeclaro.agent.discover.links import extract_links
from boeclaro.agent.discover.root_crawler import FrontierStore, RootCrawler
from boeclaro.agent.fetch import Fetcher
from boeclaro.config import SourceConfig

_BULLETIN = re.compile(r"/boja/\d{4}/\d{1,3}/(c\d+/)?$")
# Disposición: BOJAaa-nnn-ppppp-rrrrr-vv_xxxxxxxx.pdf; el sumario carece de -rrrrr-vv.
_DISPOSITION = re.compile(r"/BOJA\d{2}-\d{3}-\d{5}-\d+-\d+_\d+\.pdf$", re.IGNORECASE)


def day_url(root: str, day: date) -> str:
    return urljoin(root if root.endswith("/") else root + "/", f"{day:%Y%m%d}.html")


def bulletin_urls(html: str, page_url: str) -> list[str]:
    """Índices de boletín enlazados desde la página del día."""
    return [url for url in extract_links(html, page_url) if _BULLETIN.search(urlparse(url).path)]


def is_disposition_pdf(url: str) -> bool:
    return bool(_DISPOSITION.search(urlparse(url).path))


def discover_boja(
    fetcher: Fetcher,
    source: SourceConfig,
    day: date,
    frontier_store: FrontierStore | None = None,
    *,
    fresh: bool = False,
) -> Iterator[Discovered]:
    """PDF de las disposiciones publicadas en el BOJA un día concreto."""
    if source.root is None:
        raise ValueError(f"La fuente '{source.id}' no tiene root")
    page = fetcher.fetch_page(day_url(str(source.root), day))
    if page is None:
        return
    seen: set[str] = set()
    for bulletin in bulletin_urls(page.text, page.url):
        crawler = RootCrawler(
            fetcher,
            source.crawl,
            source.id,
            frontier_store,
            scope=bulletin,
            accept_pdf=is_disposition_pdf,
        )
        key = f"{source.id}{urlparse(bulletin).path}"
        for found in crawler.run([bulletin], key=key, fresh=fresh):
            if found.url not in seen:
                seen.add(found.url)
                yield found
