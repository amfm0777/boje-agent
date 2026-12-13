"""Sube las imágenes de página a Cloudflare R2 (API compatible con S3).

Así el repo no crece con cada documento: la web carga las imágenes desde la URL pública
del bucket (``NEXT_PUBLIC_PAGES_BASE_URL``). Las claves se leen de variables de entorno
(``.env`` en local, secretos en GitHub Actions), nunca del YAML ni del repo.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client

PREFIX = "pages/"
CACHE_CONTROL = "public, max-age=86400"
REQUIRED_ENV = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


class R2ConfigError(RuntimeError):
    """Falta alguna variable de entorno de R2."""


@dataclass(frozen=True)
class R2Settings:
    account_id: str
    access_key_id: str
    secret_access_key: str
    bucket: str

    @classmethod
    def from_env(cls) -> R2Settings:
        missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
        if missing:
            raise R2ConfigError(
                "Faltan variables de R2 en el entorno o en .env: " + ", ".join(missing)
            )
        return cls(*(os.environ[name].strip() for name in REQUIRED_ENV))

    @property
    def endpoint(self) -> str:
        return f"https://{self.account_id}.r2.cloudflarestorage.com"


class ObjectStore(Protocol):
    """Lo mínimo que se usa del cliente S3 (permite probar sin red)."""

    def existing(self) -> dict[str, int]: ...

    def put(self, key: str, body: bytes) -> None: ...


class S3ObjectStore:
    def __init__(self, settings: R2Settings, client: S3Client | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client(
                "s3",
                endpoint_url=settings.endpoint,
                aws_access_key_id=settings.access_key_id,
                aws_secret_access_key=settings.secret_access_key,
                region_name="auto",
            )
        self._client = client
        self._bucket = settings.bucket

    def existing(self) -> dict[str, int]:
        sizes: dict[str, int] = {}
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self._bucket, Prefix=PREFIX):
            for obj in page.get("Contents", []):
                sizes[obj["Key"]] = obj["Size"]
        return sizes

    def put(self, key: str, body: bytes) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=body,
            ContentType="image/jpeg",
            CacheControl=CACHE_CONTROL,
        )


@dataclass(frozen=True)
class UploadResult:
    uploaded: list[str]
    skipped: int


def _images(pages_dir: Path) -> Iterator[tuple[str, Path]]:
    for path in sorted(pages_dir.glob("*/*.jpg")):
        yield f"{PREFIX}{path.parent.name}/{path.name}", path


def upload_pages(pages_dir: Path, store: ObjectStore, *, dry_run: bool = False) -> UploadResult:
    """Sube las imágenes que faltan o cambiaron de tamaño; las demás se dejan como están."""
    if not pages_dir.is_dir():
        raise FileNotFoundError(f"No existe la carpeta de imágenes {pages_dir}; ejecuta export-web")
    remote = store.existing()
    uploaded: list[str] = []
    skipped = 0
    for key, path in _images(pages_dir):
        if remote.get(key) == path.stat().st_size:
            skipped += 1
            continue
        if not dry_run:
            store.put(key, path.read_bytes())
        uploaded.append(key)
    return UploadResult(uploaded=uploaded, skipped=skipped)
