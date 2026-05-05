"""Phase 1 storage backend: local filesystem."""
from __future__ import annotations

from pathlib import Path

import config
from integrations.storage_base import StorageBackend
from utils.logger import get_logger

logger = get_logger(__name__)


class LocalStorage(StorageBackend):
    """Local filesystem implementation of StorageBackend.

    Parameters
    ----------
    root
        Optional anchor directory.  Relative paths are resolved under root;
        absolute paths are used as-is.  When None all paths are used as-is.
    """

    def __init__(self, root: Path | None = None) -> None:
        self.root: Path | None = Path(root).resolve() if root else None

    # ------------------------------------------------------------------ helpers

    def _resolve(self, path: str) -> Path:
        p = Path(path)
        if self.root and not p.is_absolute():
            p = self.root / p
        return p.resolve()

    # ------------------------------------------------------------------ StorageBackend

    def list_files(self, folder: str) -> list[str]:
        """Return all supported files under *folder* recursively, sorted."""
        target = self._resolve(folder)
        if not target.exists():
            logger.warning("list_files: folder does not exist: %s", target)
            return []
        results: list[str] = []
        for p in target.rglob("*"):
            if p.is_file() and p.suffix.lower() in config.SUPPORTED_EXTENSIONS:
                results.append(str(p.as_posix()))
        return sorted(results)

    def read_file(self, path: str) -> bytes:
        target = self._resolve(path)
        if not target.is_file():
            raise FileNotFoundError(f"No such file: {target}")
        return target.read_bytes()

    def write_file(self, path: str, content: bytes) -> None:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        logger.debug("wrote %d bytes → %s", len(content), target)

    def create_folder(self, path: str) -> None:
        self._resolve(path).mkdir(parents=True, exist_ok=True)

    def file_exists(self, path: str) -> bool:
        return self._resolve(path).is_file()
