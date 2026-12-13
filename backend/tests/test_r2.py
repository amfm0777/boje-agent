"""Subida de imágenes de página a R2 con un almacén simulado (sin red)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from boeclaro.cli import app
from boeclaro.r2 import REQUIRED_ENV, R2ConfigError, R2Settings, upload_pages


class FakeStore:
    def __init__(self, existing: dict[str, int] | None = None) -> None:
        self.objects: dict[str, bytes] = {}
        self._existing = existing or {}

    def existing(self) -> dict[str, int]:
        return dict(self._existing)

    def put(self, key: str, body: bytes) -> None:
        self.objects[key] = body


def make_pages(root: Path) -> Path:
    pages = root / "pages"
    for doc, n, data in [("DOC-A", 1, b"aaaa"), ("DOC-A", 2, b"bb"), ("DOC-B", 1, b"c")]:
        (pages / doc).mkdir(parents=True, exist_ok=True)
        (pages / doc / f"{n}.jpg").write_bytes(data)
    return pages


def test_sube_solo_lo_nuevo_o_cambiado(tmp_path: Path) -> None:
    pages = make_pages(tmp_path)
    store = FakeStore({"pages/DOC-A/1.jpg": 4, "pages/DOC-A/2.jpg": 99})

    result = upload_pages(pages, store)

    assert result.skipped == 1
    assert result.uploaded == ["pages/DOC-A/2.jpg", "pages/DOC-B/1.jpg"]
    assert store.objects == {"pages/DOC-A/2.jpg": b"bb", "pages/DOC-B/1.jpg": b"c"}


def test_dry_run_no_sube(tmp_path: Path) -> None:
    store = FakeStore()
    result = upload_pages(make_pages(tmp_path), store, dry_run=True)
    assert len(result.uploaded) == 3 and store.objects == {}


def test_carpeta_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        upload_pages(tmp_path / "no", FakeStore())


def test_faltan_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED_ENV:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("R2_BUCKET", "paginas")
    with pytest.raises(R2ConfigError, match="R2_ACCOUNT_ID, R2_ACCESS_KEY_ID"):
        R2Settings.from_env()


def test_ajustes_desde_entorno(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in REQUIRED_ENV:
        monkeypatch.setenv(name, f" {name.lower()} ")
    settings = R2Settings.from_env()
    assert settings.bucket == "r2_bucket"
    assert settings.endpoint == "https://r2_account_id.r2.cloudflarestorage.com"


def test_cli_sin_claves_falla_con_mensaje(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # sin .env en la carpeta actual
    for name in REQUIRED_ENV:
        monkeypatch.setenv(name, "")
    result = CliRunner().invoke(app, ["upload-pages"])
    assert result.exit_code == 1
    assert "Faltan variables de R2" in result.output
