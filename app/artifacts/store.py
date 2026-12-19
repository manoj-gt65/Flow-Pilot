import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Artifact


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")


def input_fingerprint(kind: str, adapter: str, payload: dict[str, Any]) -> str:
    stable_payload = {
        key: value
        for key, value in payload.items()
        if key not in {"candidate_id", "seed", "workdir"}
    }
    return hashlib.sha256(
        canonical_json({"kind": kind, "adapter": adapter, "payload": stable_payload})
    ).hexdigest()


class ArtifactStore:
    def __init__(self, root: str | None = None):
        self.settings = get_settings()
        self.root = Path(root or get_settings().artifact_dir)
        self._client = None
        self._bucket_ready = False
        if self.settings.object_endpoint:
            from minio import Minio

            endpoint = self.settings.object_endpoint.removeprefix("http://").removeprefix(
                "https://"
            )
            secure = self.settings.object_endpoint.startswith("https://")
            self._client = Minio(
                endpoint,
                access_key=self.settings.object_access_key,
                secret_key=self.settings.object_secret_key,
                secure=secure,
            )

    def put(self, session: Session, value: Any, metadata: dict[str, Any]) -> str:
        content = canonical_json(value)
        digest = hashlib.sha256(content).hexdigest()
        if self._client:
            from io import BytesIO

            self._ensure_bucket()
            if not self._exists(digest):
                self._client.put_object(
                    self.settings.object_bucket,
                    digest,
                    BytesIO(content),
                    len(content),
                    content_type="application/json",
                )
            target_path = f"s3://{self.settings.object_bucket}/{digest}"
        else:
            target = self.root / digest[:2] / digest
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                target.write_bytes(content)
            target_path = str(target)
        row = session.get(Artifact, digest)
        if row is None:
            session.add(
                Artifact(
                    hash=digest, path=target_path, size_bytes=len(content), metadata_json=metadata
                )
            )
        return digest

    def get(self, session: Session, digest: str) -> Any | None:
        row = session.get(Artifact, digest)
        if row is None:
            return None
        if row.path.startswith("s3://") and self._client:
            response = self._client.get_object(self.settings.object_bucket, digest)
            try:
                content = response.read()
            finally:
                response.close()
                response.release_conn()
            return json.loads(content)
        path = Path(row.path)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def _exists(self, digest: str) -> bool:
        if self._client is None:
            return False
        from minio.error import S3Error

        try:
            self._client.stat_object(self.settings.object_bucket, digest)
            return True
        except S3Error as exc:
            if exc.code in {"NoSuchKey", "NoSuchObject"}:
                return False
            raise

    def _ensure_bucket(self) -> None:
        if self._client and not self._bucket_ready:
            if not self._client.bucket_exists(self.settings.object_bucket):
                try:
                    self._client.make_bucket(self.settings.object_bucket)
                except Exception:
                    if not self._client.bucket_exists(self.settings.object_bucket):
                        raise
            self._bucket_ready = True

    def find_cached(self, session: Session, fingerprint: str) -> tuple[str, Any] | None:
        rows = session.scalars(select(Artifact).order_by(Artifact.created_at)).all()
        for row in rows:
            if row.metadata_json.get("input_fingerprint") == fingerprint:
                value = self.get(session, row.hash)
                if value is not None:
                    return row.hash, value
        return None
