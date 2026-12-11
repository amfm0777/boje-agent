"""Identificadores de documento a partir de la URL o del nombre del PDF."""

from __future__ import annotations

import re
from urllib.parse import unquote, urlparse

_BOE_ID = re.compile(r"BOE-[A-Z]-\d{4}-\d+")
_BOJA_ID = re.compile(r"BOJA\d{2}-\d{3}-\d{5}")


def doc_id_from_name(name: str, sha256: str) -> str:
    """Devuelve ``BOE-A-AAAA-NNNNN``, ``BOJAAA-NNN-NNNNN`` o ``DOC-<sha>`` si no se reconoce."""
    filename = unquote(urlparse(name).path).rsplit("/", 1)[-1] or name
    for pattern in (_BOE_ID, _BOJA_ID):
        match = pattern.search(filename)
        if match:
            return match.group(0)
    return f"DOC-{sha256[:16]}"
