from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

import boto3

from app.core.config import get_settings


class StorageBackend(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...

    def get(self, key: str) -> bytes: ...

    def delete(self, key: str) -> None: ...


class LocalStorage:
    """Local filesystem storage for development only."""

    def __init__(self, root_dir: str | Path) -> None:
        self._root = Path(root_dir).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _resolve_safe(self, key: str) -> Path:
        if not key or key.startswith("/") or "\\" in key or ".." in Path(key).parts:
            raise ValueError(f"Invalid storage key: {key}")
        target = (self._root / key).resolve()
        if not target.is_relative_to(self._root):
            raise ValueError(f"Invalid storage key (path traversal): {key}")
        return target

    def put(self, key: str, data: bytes, content_type: str) -> None:
        target = self._resolve_safe(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def get(self, key: str) -> bytes:
        target = self._resolve_safe(key)
        if not target.is_file():
            raise FileNotFoundError(f"Object not found: {key}")
        return target.read_bytes()

    def delete(self, key: str) -> None:
        target = self._resolve_safe(key)
        if target.is_file():
            target.unlink()


class S3Storage:
    """S3-compatible object storage backend."""

    def __init__(self, bucket: str, client: Any) -> None:
        self._bucket = bucket
        self._client = client

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )

    def get(self, key: str) -> bytes:
        resp = self._client.get_object(Bucket=self._bucket, Key=key)
        return resp["Body"].read()

    def delete(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)


def validate_storage_config() -> None:
    """Refuse to run in production with ephemeral local storage."""
    settings = get_settings()
    backend = settings.STORAGE_BACKEND.strip().lower()
    if settings.APP_ENV.strip().lower() == "production" and backend == "local":
        raise RuntimeError(
            "APP_ENV=production cannot use STORAGE_BACKEND=local because Render's filesystem is ephemeral; configure STORAGE_BACKEND=s3."
        )
    if backend not in {"local", "s3"}:
        raise RuntimeError(f"Unsupported STORAGE_BACKEND: {settings.STORAGE_BACKEND}")


@lru_cache
def get_storage_backend() -> StorageBackend:
    validate_storage_config()
    settings = get_settings()
    if settings.STORAGE_BACKEND.strip().lower() == "local":
        return LocalStorage(settings.STORAGE_LOCAL_DIR)

    client_kwargs: dict[str, Any] = {
        "region_name": settings.S3_REGION or "auto",
        "aws_access_key_id": settings.S3_ACCESS_KEY_ID,
        "aws_secret_access_key": settings.S3_SECRET_ACCESS_KEY,
    }
    if settings.S3_ENDPOINT_URL:
        client_kwargs["endpoint_url"] = settings.S3_ENDPOINT_URL
    client = boto3.client("s3", **client_kwargs)
    return S3Storage(bucket=settings.S3_BUCKET, client=client)
