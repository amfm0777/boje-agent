"""Descarga responsable de PDFs: robots.txt, límite de velocidad, reintentos y SHA-256."""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from boeclaro.config import CrawlerConfig

log = logging.getLogger(__name__)

RETRY_STATUS = {429, 500, 502, 503, 504}


class FetchError(Exception):
    """La URL no se pudo descargar o no es un PDF válido."""


@dataclass(frozen=True)
class FetchedPage:
    url: str
    text: str
    content_type: str


@dataclass(frozen=True)
class FetchedPdf:
    url: str
    content: bytes
    sha256: str
    fetched_at: datetime
    etag: str | None = None
    last_modified: str | None = None


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Fetcher:
    def __init__(
        self,
        config: CrawlerConfig,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.client = client or httpx.Client(
            headers={"User-Agent": config.user_agent},
            timeout=config.timeout_s,
            follow_redirects=True,
        )
        self._sleep = sleep
        self._clock = clock
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, RobotFileParser | bool] = {}

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> Fetcher:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _throttle(self, url: str) -> None:
        host = urlparse(url).netloc
        interval = 1 / self.config.rate_limit_rps
        last = self._last_request.get(host)
        if last is not None:
            wait = interval - (self._clock() - last)
            if wait > 0:
                self._sleep(wait)
        self._last_request[host] = self._clock()

    def allowed(self, url: str) -> bool:
        """Comprueba robots.txt (RFC 9309: 4xx permite todo, 5xx o error lo prohíbe)."""
        if not self.config.respect_robots_txt:
            return True
        parts = urlparse(url)
        base = f"{parts.scheme}://{parts.netloc}"
        rules = self._robots.get(base)
        if rules is None:
            rules = self._load_robots(base)
            self._robots[base] = rules
        if isinstance(rules, bool):
            return rules
        return rules.can_fetch(self.config.user_agent, url)

    def _load_robots(self, base: str) -> RobotFileParser | bool:
        try:
            self._throttle(base)
            response = self.client.get(f"{base}/robots.txt")
        except httpx.HTTPError as exc:
            log.warning("No se pudo leer robots.txt de %s: %s", base, exc)
            return False
        if response.status_code >= 500:
            return False
        if response.status_code >= 400:
            return True
        parser = RobotFileParser()
        parser.parse(response.text.splitlines())
        return parser

    def fetch(
        self, url: str, etag: str | None = None, last_modified: str | None = None
    ) -> FetchedPdf | None:
        """Descarga un PDF. Devuelve ``None`` si el servidor responde 304 (sin cambios)."""
        if not self.allowed(url):
            raise FetchError(f"robots.txt no permite descargar {url}")
        headers: dict[str, str] = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified

        return self._with_retries(url, lambda: self._download(url, headers))

    def fetch_page(self, url: str, accept: str = "text/html") -> FetchedPage | None:
        """Descarga una página HTML o JSON. Devuelve ``None`` si responde 404."""
        if not self.allowed(url):
            raise FetchError(f"robots.txt no permite descargar {url}")
        return self._with_retries(url, lambda: self._get_page(url, accept))

    def _with_retries[T](self, url: str, attempt_once: Callable[[], T | int]) -> T:
        last_error = ""
        for attempt in range(self.config.retries + 1):
            if attempt:
                self._sleep(2.0**attempt)
            self._throttle(url)
            try:
                result = attempt_once()
            except httpx.TransportError as exc:
                last_error = str(exc)
                continue
            if isinstance(result, int):
                last_error = f"HTTP {result}"
                continue
            return result
        raise FetchError(
            f"No se pudo descargar {url} tras {self.config.retries + 1} intentos: {last_error}"
        )

    def _get_page(self, url: str, accept: str) -> FetchedPage | None | int:
        response = self.client.get(url, headers={"Accept": accept})
        if response.status_code == 404:
            return None
        if response.status_code in RETRY_STATUS:
            return response.status_code
        if response.status_code != 200:
            raise FetchError(f"{url} respondió HTTP {response.status_code}")
        if len(response.content) > self.config.max_pdf_mb * 1024 * 1024:
            raise FetchError(f"{url} supera max_pdf_mb ({self.config.max_pdf_mb} MB)")
        return FetchedPage(
            url=str(response.url),
            text=response.text,
            content_type=response.headers.get("Content-Type", ""),
        )

    def _download(self, url: str, headers: dict[str, str]) -> FetchedPdf | None | int:
        max_bytes = self.config.max_pdf_mb * 1024 * 1024
        with self.client.stream("GET", url, headers=headers) as response:
            if response.status_code == 304:
                return None
            if response.status_code in RETRY_STATUS:
                return response.status_code
            if response.status_code != 200:
                raise FetchError(f"{url} respondió HTTP {response.status_code}")
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > max_bytes:
                raise FetchError(f"{url} supera max_pdf_mb ({self.config.max_pdf_mb} MB)")
            chunks: list[bytes] = []
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > max_bytes:
                    raise FetchError(f"{url} supera max_pdf_mb ({self.config.max_pdf_mb} MB)")
                chunks.append(chunk)
            content = b"".join(chunks)
            if not content.startswith(b"%PDF-"):
                raise FetchError(f"{url} no es un PDF")
            return FetchedPdf(
                url=str(response.url),
                content=content,
                sha256=sha256_of(content),
                fetched_at=datetime.now(UTC),
                etag=response.headers.get("ETag"),
                last_modified=response.headers.get("Last-Modified"),
            )
