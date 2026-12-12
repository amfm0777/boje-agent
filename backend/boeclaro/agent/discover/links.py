"""Extracción de enlaces de una página HTML con la biblioteca estándar."""

from __future__ import annotations

import re
from collections.abc import Iterable
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlparse

MAX_CONTEXT = 4000  # caracteres de texto previos a un enlace PDF que se conservan


class _LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.hrefs: list[str] = []
        self.contexts: list[str] = []  # texto desde el enlace PDF anterior, por enlace
        self.base: str | None = None
        self._text: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag in ("script", "style"):
            self._skip += 1
        elif tag == "base" and values.get("href"):
            self.base = values["href"]
        elif tag == "a" and values.get("href"):
            href = values["href"] or ""
            self.hrefs.append(href)
            self.contexts.append(" ".join(self._text)[-MAX_CONTEXT:])
            if is_pdf_url(href.strip()):
                self._text = []

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self._text.append(data.strip())


def extract_links_with_context(html: str, page_url: str) -> list[tuple[str, str]]:
    """Enlaces http(s) absolutos, sin fragmento ni repetidos, con el texto que los precede.

    Para un PDF, el contexto es el texto desde el PDF anterior: en las páginas de sección
    del BOJA es el texto completo de la disposición.
    """
    parser = _LinkParser()
    parser.feed(html)
    base = urljoin(page_url, parser.base) if parser.base else page_url
    seen: set[str] = set()
    links: list[tuple[str, str]] = []
    for href, context in zip(parser.hrefs, parser.contexts, strict=True):
        href = href.strip()
        if not href or href.startswith(("mailto:", "javascript:", "tel:")):
            continue
        url = urldefrag(urljoin(base, href)).url
        if urlparse(url).scheme not in ("http", "https") or url in seen:
            continue
        seen.add(url)
        links.append((url, context))
    return links


def extract_links(html: str, page_url: str) -> list[str]:
    """Devuelve los enlaces http(s) absolutos, sin fragmento, en orden y sin repetir."""
    return [url for url, _ in extract_links_with_context(html, page_url)]


def is_pdf_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".pdf")


def matches_any(patterns: Iterable[str], url: str) -> bool:
    return any(re.search(pattern, url) for pattern in patterns)
