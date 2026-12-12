"""Modo urls: la lista del YAML, tal cual."""

from __future__ import annotations

from boeclaro.agent.discover import Discovered
from boeclaro.config import SourceConfig


def discover_urls(source: SourceConfig) -> list[Discovered]:
    return [Discovered(url=str(url), source_id=source.id) for url in source.urls]
