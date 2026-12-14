"""Adaptador de almacenamiento de fotografías.

Backend local (por defecto, guarda en static/uploads) o Cloudflare R2 mediante
boto3 cuando VIMARKET_STORAGE=r2. El endpoint /api/uploads no conoce el backend:
todo pasa por esta interfaz (subir, borrar, URL pública o firmada).

Variables R2 (ver docs/EXTERNAL_SERVICES_SETUP.md):
- VIMARKET_STORAGE=r2
- VIMARKET_R2_ENDPOINT, VIMARKET_R2_BUCKET, VIMARKET_R2_ACCESS_KEY_ID,
  VIMARKET_R2_SECRET_ACCESS_KEY, VIMARKET_R2_PUBLIC_BASE (opcional)
"""
from __future__ import annotations

import os
import secrets
from datetime import datetime, timezone
from urllib.parse import unquote, urlsplit

from .engine import catalog

MAX_UPLOAD_BYTES = 5 * 1024 * 1024

MAGIC_BYTES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"RIFF": "image/webp",
}
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOADS_DIR = os.path.join(PROJECT_ROOT, "static", "uploads")


def backend() -> str:
    return os.environ.get("VIMARKET_STORAGE", "local").strip().lower()


def r2_configured() -> bool:
    return all(os.environ.get(v) for v in (
        "VIMARKET_R2_ENDPOINT", "VIMARKET_R2_BUCKET",
        "VIMARKET_R2_ACCESS_KEY_ID", "VIMARKET_R2_SECRET_ACCESS_KEY"))


def missing_r2_variables() -> list[str]:
    return [v for v in ("VIMARKET_R2_ENDPOINT", "VIMARKET_R2_BUCKET",
                        "VIMARKET_R2_ACCESS_KEY_ID", "VIMARKET_R2_SECRET_ACCESS_KEY")
            if not os.environ.get(v)]


def safe_name(extension: str) -> str:
    if extension not in set(ALLOWED_IMAGE_TYPES.values()):
        raise ValueError("Extensión no permitida.")
    return secrets.token_hex(12) + extension


def _client():
    import boto3  # importación perezosa: solo se usa con VIMARKET_STORAGE=r2
    return boto3.client(
        "s3",
        endpoint_url=os.environ["VIMARKET_R2_ENDPOINT"],
        aws_access_key_id=os.environ["VIMARKET_R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["VIMARKET_R2_SECRET_ACCESS_KEY"],
        region_name=os.environ.get("VIMARKET_R2_REGION", "auto"),
    )


def save_image(data: bytes, extension: str) -> dict:
    """Guarda la imagen en el backend configurado. Devuelve url y clave."""
    name = safe_name(extension)
    if backend() == "r2":
        if not r2_configured():
            raise RuntimeError(
                "Almacenamiento R2 no configurado. Faltan: " + ", ".join(missing_r2_variables()))
        key = f"uploads/{name}"
        _client().put_object(
            Bucket=os.environ["VIMARKET_R2_BUCKET"], Key=key,
            Body=data, ContentType=_ext_content_type(extension))
        base = os.environ.get("VIMARKET_R2_PUBLIC_BASE", "").rstrip("/")
        url = f"{base}/{key}" if base else f"/api/files/{key}"
        return {"url": url, "key": key, "backend": "r2"}
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    with open(os.path.join(UPLOADS_DIR, name), "wb") as f:
        f.write(data)
    return {"url": f"/static/uploads/{name}", "key": name, "backend": "local"}


def delete_object(key: str) -> bool:
    """Eliminación autorizada (solo se llama desde endpoints con propietario verificado)."""
    if backend() == "r2":
        if not r2_configured():
            return False
        if not key.startswith("uploads/") or ".." in key.split("/"):
            raise ValueError("La clave R2 debe pertenecer al prefijo uploads/.")
        client = _client()
        from botocore.exceptions import ClientError
        try:
            client.head_object(Bucket=os.environ["VIMARKET_R2_BUCKET"], Key=key)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise
        client.delete_object(Bucket=os.environ["VIMARKET_R2_BUCKET"], Key=key)
        return True
    name = os.path.basename(key)
    if name != key or key in ("", ".", ".."):
        raise ValueError("La clave local no es válida.")
    path = os.path.join(UPLOADS_DIR, name)
    if os.path.isfile(path):
        os.remove(path)
        return True
    return False


def _ext_content_type(extension: str) -> str:
    return next(ct for ct, ext in ALLOWED_IMAGE_TYPES.items() if ext == extension)


def presigned_url(key: str, expires_seconds: int = 3600) -> str | None:
    """URL firmada de descarga (solo backend R2 configurado)."""
    if backend() != "r2" or not r2_configured():
        return None
    return _client().generate_presigned_url(
        "get_object", Params={"Bucket": os.environ["VIMARKET_R2_BUCKET"], "Key": key},
        ExpiresIn=expires_seconds)


def list_keys() -> list[str]:
    """Claves de todos los archivos almacenados (para limpieza de huérfanos)."""
    return [item["key"] for item in list_objects()]


def list_objects() -> list[dict]:
    """List stored objects with their creation/modification time."""
    if backend() == "r2":
        if not r2_configured():
            return []
        paginator = _client().get_paginator("list_objects_v2")
        return [{"key": o["Key"], "modified": o.get("LastModified")} for page in paginator.paginate(
            Bucket=os.environ["VIMARKET_R2_BUCKET"], Prefix="uploads/")
                for o in page.get("Contents", [])]
    if not os.path.isdir(UPLOADS_DIR):
        return []
    return [
        {"key": name,
         "modified": datetime.fromtimestamp(
             os.path.getmtime(os.path.join(UPLOADS_DIR, name)), timezone.utc)}
        for name in sorted(os.listdir(UPLOADS_DIR))
        if os.path.isfile(os.path.join(UPLOADS_DIR, name))
    ]


def key_from_reference(reference: str) -> str | None:
    """Resolve an app-generated image URL to its exact backend object key."""
    path = unquote(urlsplit(reference).path)
    parts = path.strip("/").split("/")
    if "uploads" in parts:
        index = len(parts) - 1 - parts[::-1].index("uploads")
        if index >= len(parts) - 1:
            return None
        return "/".join(parts[index:]) if backend() == "r2" else parts[-1]
    if backend() != "r2" and len(parts) == 1 and parts[0]:
        return parts[0]
    return None
