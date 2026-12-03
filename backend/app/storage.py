import hashlib
from pathlib import Path
import boto3
from botocore.config import Config as BotoConfig

from app.config import settings
from app.services.doc_preprocessor import FileValidationError, detect_mime_from_magic


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


class S3ObjectStorage:
    """S3-compatible object storage backend (Cloudflare R2, AWS S3, Supabase S3)."""

    def __init__(self) -> None:
        self.bucket = settings.s3_bucket_name.strip()
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url.strip() or None,
            aws_access_key_id=settings.s3_access_key_id.strip(),
            aws_secret_access_key=settings.s3_secret_access_key.strip(),
            region_name=settings.s3_region.strip() or "auto",
            config=BotoConfig(signature_version="s3v4"),
        )

    def put_bytes(self, key: str, content: bytes, content_type: str) -> None:
        self._client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=content,
            ContentType=content_type,
        )

    def get_bytes(self, key: str) -> bytes:
        resp = self._client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def presigned_url(self, key: str, expires_in: int = 300) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in,
        )


class LocalFileStorage:
    """Stores uploaded documents locally on disk and optionally mirrors to S3/R2 when configured."""

    def __init__(self, base_dir: Path | None = None):
        self.base_dir = base_dir or settings.storage_dir
        self.base_dir.mkdir(parents=True, exist_ok=True)
        self._s3: S3ObjectStorage | None = None

    @property
    def s3_client(self) -> S3ObjectStorage | None:
        if settings.is_s3_configured:
            if self._s3 is None:
                self._s3 = S3ObjectStorage()
            return self._s3
        return None

    def save_document(
        self,
        case_id: str,
        version_number: int,
        doc_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
    ) -> tuple[str, str | None, str]:
        """Returns (storage_provider, storage_key, storage_path)."""
        safe_name = Path(filename).name.replace(" ", "_")
        object_key = f"cases/{case_id}/v{version_number}/{doc_id}_{safe_name}"

        local_path = self.save_bytes(case_id, version_number, doc_id, filename, content)
        s3 = self.s3_client
        if s3 is not None:
            s3.put_bytes(object_key, content, mime_type)
            return "s3", object_key, str(local_path)
        return "local", None, str(local_path)

    def save_bytes(
        self, case_id: str, version_number: int, doc_id: str, filename: str, content: bytes
    ) -> Path:
        safe_name = Path(filename).name.replace(" ", "_")
        target_dir = self.base_dir / case_id / f"v{version_number}"
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / f"{doc_id}_{safe_name}"
        target_path.write_bytes(content)
        return target_path

    def read_bytes(self, storage_path: str | Path) -> bytes:
        return Path(storage_path).read_bytes()

    def read_document_bytes(
        self,
        storage_provider: str,
        storage_key: str | None,
        storage_path: str,
        file_bytes_fallback: bytes | None,
    ) -> bytes:
        if storage_provider == "s3" and storage_key and self.s3_client is not None:
            try:
                return self.s3_client.get_bytes(storage_key)
            except Exception:
                pass
        disk = Path(storage_path)
        if disk.exists():
            return disk.read_bytes()
        if file_bytes_fallback is not None:
            return file_bytes_fallback
        raise FileNotFoundError(f"Document bytes unavailable for path '{storage_path}'.")


__all__ = [
    "FileValidationError",
    "LocalFileStorage",
    "S3ObjectStorage",
    "detect_mime_from_magic",
    "sha256_bytes",
]
