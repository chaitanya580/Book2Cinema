"""Private object storage with signed URLs.

Keys always start with ``<user_id>/`` so ownership is visible in the path (and enforced by the
Supabase storage policy). Media is never public: the API mints short-lived signed URLs after an
ownership check.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import mimetypes
import shutil
import time
import urllib.parse
from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path

import httpx

from app.core.config import get_settings


class StorageError(Exception):
    pass


class Storage(ABC):
    @abstractmethod
    def put_bytes(self, key: str, data: bytes, content_type: str) -> None: ...

    @abstractmethod
    def put_file(self, key: str, path: Path, content_type: str) -> None: ...

    @abstractmethod
    def get_bytes(self, key: str) -> bytes: ...

    @abstractmethod
    def download_to(self, key: str, dest: Path) -> Path: ...

    @abstractmethod
    def exists(self, key: str) -> bool: ...

    @abstractmethod
    def size(self, key: str) -> int: ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> int: ...

    @abstractmethod
    def signed_url(self, key: str, ttl: int | None = None, download_name: str | None = None) -> str: ...


def _safe_key(key: str) -> str:
    parts = [p for p in key.split("/") if p]
    if not parts or any(p in (".", "..") or "\\" in p for p in parts):
        raise StorageError("invalid storage key")
    return "/".join(parts)


# --------------------------------------------------------------------------- local
def sign_local(key: str, expires: int, download: str | None) -> str:
    msg = f"{key}|{expires}|{download or ''}".encode()
    sig = hmac.new(get_settings().app_secret.encode(), msg, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(sig).decode().rstrip("=")


def verify_local_signature(key: str, expires: int, download: str | None, sig: str) -> bool:
    if expires < int(time.time()):
        return False
    return hmac.compare_digest(sign_local(key, expires, download), sig)


class LocalStorage(Storage):
    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def path_for(self, key: str) -> Path:
        p = (self.root / _safe_key(key)).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise StorageError("path escapes storage root")
        return p

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        p = self.path_for(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(p)

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        p = self.path_for(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".part")
        shutil.copyfile(path, tmp)
        tmp.replace(p)

    def get_bytes(self, key: str) -> bytes:
        p = self.path_for(key)
        if not p.exists():
            raise StorageError(f"missing object {key}")
        return p.read_bytes()

    def download_to(self, key: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.path_for(key), dest)
        return dest

    def exists(self, key: str) -> bool:
        return self.path_for(key).is_file()

    def size(self, key: str) -> int:
        return self.path_for(key).stat().st_size

    def delete_prefix(self, prefix: str) -> int:
        p = self.path_for(prefix)
        if p.is_dir():
            n = sum(1 for f in p.rglob("*") if f.is_file())
            shutil.rmtree(p)
            return n
        if p.is_file():
            p.unlink()
            return 1
        return 0

    def signed_url(self, key: str, ttl: int | None = None, download_name: str | None = None) -> str:
        s = get_settings()
        key = _safe_key(key)
        expires = int(time.time()) + (ttl or s.signed_url_ttl_seconds)
        q = {"exp": expires, "sig": sign_local(key, expires, download_name)}
        if download_name:
            q["download"] = download_name
        return f"{s.public_api_url.rstrip('/')}/api/media/local/{urllib.parse.quote(key)}?{urllib.parse.urlencode(q)}"


# --------------------------------------------------------------------------- supabase
class SupabaseStorage(Storage):
    def __init__(self, url: str, service_key: str, bucket: str) -> None:
        if not url or not service_key:
            raise StorageError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for Supabase storage")
        self.base = f"{url.rstrip('/')}/storage/v1"
        self.bucket = bucket
        self.client = httpx.Client(timeout=120, headers={"Authorization": f"Bearer {service_key}",
                                                          "apikey": service_key})

    def _obj(self, key: str) -> str:
        return f"{self.base}/object/{self.bucket}/{urllib.parse.quote(_safe_key(key))}"

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        r = self.client.post(self._obj(key), content=data, headers={"Content-Type": content_type, "x-upsert": "true"})
        if r.status_code >= 300:
            raise StorageError(f"upload failed ({r.status_code})")

    def put_file(self, key: str, path: Path, content_type: str) -> None:
        with path.open("rb") as f:
            r = self.client.post(self._obj(key), content=f, headers={"Content-Type": content_type, "x-upsert": "true"})
        if r.status_code >= 300:
            raise StorageError(f"upload failed ({r.status_code})")

    def get_bytes(self, key: str) -> bytes:
        r = self.client.get(f"{self.base}/object/authenticated/{self.bucket}/{urllib.parse.quote(_safe_key(key))}")
        if r.status_code >= 300:
            raise StorageError(f"download failed ({r.status_code})")
        return r.content

    def download_to(self, key: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"{self.base}/object/authenticated/{self.bucket}/{urllib.parse.quote(_safe_key(key))}"
        with self.client.stream("GET", url) as r:
            if r.status_code >= 300:
                raise StorageError(f"download failed ({r.status_code})")
            with dest.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
        return dest

    def _info(self, key: str) -> dict | None:
        r = self.client.get(f"{self.base}/object/info/authenticated/{self.bucket}/{urllib.parse.quote(_safe_key(key))}")
        return r.json() if r.status_code == 200 else None

    def exists(self, key: str) -> bool:
        return self._info(key) is not None

    def size(self, key: str) -> int:
        info = self._info(key) or {}
        return int(info.get("size") or (info.get("metadata") or {}).get("size") or 0)

    def delete_prefix(self, prefix: str) -> int:
        r = self.client.post(f"{self.base}/object/list/{self.bucket}",
                             json={"prefix": _safe_key(prefix), "limit": 1000})
        names = [f"{_safe_key(prefix)}/{o['name']}" for o in (r.json() if r.status_code == 200 else [])]
        if names:
            self.client.request("DELETE", f"{self.base}/object/{self.bucket}", json={"prefixes": names})
        return len(names)

    def signed_url(self, key: str, ttl: int | None = None, download_name: str | None = None) -> str:
        s = get_settings()
        r = self.client.post(f"{self.base}/object/sign/{self.bucket}/{urllib.parse.quote(_safe_key(key))}",
                             json={"expiresIn": ttl or s.signed_url_ttl_seconds})
        if r.status_code >= 300:
            raise StorageError(f"could not sign URL ({r.status_code})")
        signed = r.json().get("signedURL") or r.json().get("signedUrl")
        url = f"{s.supabase_url.rstrip('/')}/storage/v1{signed}"
        if download_name:
            url += "&download=" + urllib.parse.quote(download_name)
        return url


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "supabase":
        return SupabaseStorage(s.supabase_url, s.supabase_service_role_key, s.storage_bucket)
    return LocalStorage(s.local_storage_dir)


def guess_mime(path: str) -> str:
    return mimetypes.guess_type(path)[0] or "application/octet-stream"
