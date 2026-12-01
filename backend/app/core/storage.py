"""Storage interface implementation: local disk (S3-compatible backend plugs in via config)."""

from pathlib import Path

from app.core.config import settings


class LocalStorage:
    """Stores blobs under settings.storage_path. Keys must be relative, no '..'."""

    def __init__(self, root: str | None = None) -> None:
        self.root = Path(root or settings.storage_path)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise ValueError("invalid storage key")
        return p

    def save(self, key: str, data: bytes) -> str:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        return key

    def load(self, key: str) -> bytes:
        return self._path(key).read_bytes()


def get_storage() -> LocalStorage:
    """Factory; selects backend from settings.storage_backend (only 'local' for now)."""
    return LocalStorage()
