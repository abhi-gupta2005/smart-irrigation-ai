"""Object storage for crop photographs.

* ``LocalStorage``    – files under LOCAL_STORAGE_DIR (default; fully tested).
* ``SupabaseStorage`` – Supabase Storage REST API (private bucket, service-role key).
  INTEGRATION STATUS: implemented from the documented API and unit-tested with a mocked
  transport; not exercised against a live Supabase project in this repository's test run.
  Activate with STORAGE_PROVIDER=supabase, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and a
  private bucket named SUPABASE_STORAGE_BUCKET.

Objects are never public: images are only served through the authenticated API, which
checks ownership first. Object keys are ``<owner>/<farm>/<field>/<image>.<ext>``.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Protocol

import httpx

from app.config.settings import get_settings
from app.services.errors import NotFoundError, UnavailableError

_SAFE_KEY = re.compile(r"^[A-Za-z0-9_\-./]+$")


def _check_key(key: str) -> str:
    if not _SAFE_KEY.match(key) or ".." in key or key.startswith("/"):
        raise ValueError(f"Unsafe storage key: {key!r}")
    return key


class Storage(Protocol):
    name: str

    def save(self, key: str, data: bytes, content_type: str) -> None: ...
    def load(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    name = "local"

    def __init__(self, base_dir: str | Path) -> None:
        self.base = Path(base_dir).resolve()
        self.base.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.base / _check_key(key)).resolve()
        if self.base not in path.parents:
            raise ValueError("Storage key escapes the storage directory")
        return path

    def save(self, key: str, data: bytes, content_type: str) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def load(self, key: str) -> bytes:
        path = self._path(key)
        if not path.is_file():
            raise NotFoundError("Stored image not found")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class SupabaseStorage:
    name = "supabase"

    def __init__(self, transport: Optional[httpx.BaseTransport] = None) -> None:
        settings = get_settings()
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise RuntimeError("STORAGE_PROVIDER=supabase requires SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
        self._base = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}"
        self._headers = {"Authorization": f"Bearer {settings.supabase_service_role_key}",
                         "apikey": settings.supabase_service_role_key}
        self._client = httpx.Client(timeout=30.0, transport=transport)

    def _request(self, method: str, key: str, **kwargs) -> httpx.Response:
        try:
            response = self._client.request(method, f"{self._base}/{_check_key(key)}", **kwargs)
        except httpx.HTTPError as exc:
            raise UnavailableError("Image storage is unreachable", code="storage_unavailable") from exc
        if response.status_code == 404:
            raise NotFoundError("Stored image not found")
        if response.status_code >= 400:
            raise UnavailableError(f"Image storage error ({response.status_code})", code="storage_error")
        return response

    def save(self, key: str, data: bytes, content_type: str) -> None:
        self._request("POST", key, content=data,
                      headers={**self._headers, "Content-Type": content_type, "x-upsert": "true"})

    def load(self, key: str) -> bytes:
        return self._request("GET", key, headers=self._headers).content

    def delete(self, key: str) -> None:
        try:
            self._request("DELETE", key, headers=self._headers)
        except NotFoundError:
            pass


_storage: Optional[Storage] = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        settings = get_settings()
        if settings.storage_provider.lower() == "supabase":
            _storage = SupabaseStorage()
        else:
            _storage = LocalStorage(settings.local_storage_dir)
    return _storage


def set_storage(storage: Optional[Storage]) -> None:
    global _storage
    _storage = storage
