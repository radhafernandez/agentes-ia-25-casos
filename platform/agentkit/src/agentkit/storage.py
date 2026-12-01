"""Almacenamiento de objetos con interfaz común: S3, Cloud Storage, Azure Blob o disco local."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path

from .config import Settings, get_settings


class BlobStore(ABC):
    @abstractmethod
    def get(self, key: str) -> bytes: ...

    @abstractmethod
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str: ...

    @abstractmethod
    def list(self, prefix: str = "") -> list[str]: ...

    def delete(self, key: str) -> None:
        """Borra un objeto. Con versionado activo, la nube conserva versiones previas hasta que expire su regla de ciclo de vida."""
        raise NotImplementedError

    def download_to(self, key: str, path: str | Path) -> Path:
        """Copia un objeto a un archivo local sin cargarlo entero en memoria (videos, audio). Las nubes lo hacen por partes."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self.get(key))
        return path

    def size(self, key: str) -> int:
        """Tamaño en bytes de un objeto."""
        return len(self.get(key))


class LocalStore(BlobStore):
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def get(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def list(self, prefix: str = "") -> list[str]:
        base = self.root
        return sorted(str(p.relative_to(base)) for p in base.rglob("*") if p.is_file() and str(p.relative_to(base)).startswith(prefix))

    def delete(self, key: str) -> None:
        (self.root / key).unlink(missing_ok=True)

    def download_to(self, key: str, path: str | Path) -> Path:
        import shutil

        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.root / key, path)
        return path

    def size(self, key: str) -> int:
        return (self.root / key).stat().st_size


class S3Store(BlobStore):
    def __init__(self, bucket: str, region: str | None = None):
        import boto3

        self.bucket = bucket
        self.s3 = boto3.client("s3", region_name=region)

    def get(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        # El bucket aplica cifrado SSE-KMS por defecto (ver módulo Terraform aws-agent-base).
        self.s3.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)
        return f"s3://{self.bucket}/{key}"

    def list(self, prefix: str = "") -> list[str]:
        keys: list[str] = []
        for page in self.s3.get_paginator("list_objects_v2").paginate(Bucket=self.bucket, Prefix=prefix):
            keys += [o["Key"] for o in page.get("Contents", [])]
        return keys

    def delete(self, key: str) -> None:
        self.s3.delete_object(Bucket=self.bucket, Key=key)

    def download_to(self, key: str, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.s3.download_file(self.bucket, key, str(path))
        return path

    def size(self, key: str) -> int:
        return int(self.s3.head_object(Bucket=self.bucket, Key=key)["ContentLength"])


class GCSStore(BlobStore):
    def __init__(self, bucket: str, project: str | None = None):
        from google.cloud import storage

        self.bucket = storage.Client(project=project).bucket(bucket)

    def get(self, key: str) -> bytes:
        return self.bucket.blob(key).download_as_bytes()

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.bucket.blob(key).upload_from_string(data, content_type=content_type)
        return f"gs://{self.bucket.name}/{key}"

    def list(self, prefix: str = "") -> list[str]:
        return [b.name for b in self.bucket.list_blobs(prefix=prefix)]

    def delete(self, key: str) -> None:
        self.bucket.blob(key).delete()

    def download_to(self, key: str, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.bucket.blob(key).download_to_filename(str(path))
        return path

    def size(self, key: str) -> int:
        blob = self.bucket.get_blob(key)
        if blob is None:
            raise FileNotFoundError(key)
        return int(blob.size)


class AzureBlobStore(BlobStore):
    def __init__(self, account_url: str, container: str):
        from azure.identity import DefaultAzureCredential
        from azure.storage.blob import BlobServiceClient

        self.container = BlobServiceClient(account_url, credential=DefaultAzureCredential()).get_container_client(container)

    def get(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        from azure.storage.blob import ContentSettings

        self.container.upload_blob(key, data, overwrite=True, content_settings=ContentSettings(content_type=content_type))
        return f"{self.container.url}/{key}"

    def list(self, prefix: str = "") -> list[str]:
        return [b.name for b in self.container.list_blobs(name_starts_with=prefix)]

    def delete(self, key: str) -> None:
        self.container.delete_blob(key, delete_snapshots="include")

    def download_to(self, key: str, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            self.container.download_blob(key, max_concurrency=4).readinto(f)
        return path

    def size(self, key: str) -> int:
        return int(self.container.get_blob_client(key).get_blob_properties().size)


def get_store(settings: Settings | None = None, local_root: str = ".data") -> BlobStore:
    s = settings or get_settings()
    if s.cloud == "aws":
        s.require("bucket")
        return S3Store(s.bucket, s.aws_region)
    if s.cloud == "gcp":
        s.require("bucket")
        return GCSStore(s.bucket, s.gcp_project)
    if s.cloud == "azure":
        s.require("azure_storage_url", "bucket")
        return AzureBlobStore(s.azure_storage_url, s.bucket)
    return LocalStore(local_root)
