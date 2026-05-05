"""Filesystem helpers used across the pipeline.

These helpers operate on local `pathlib.Path` objects only. Anything that
must work transparently across local FS and Google Drive should go through
`integrations.storage_base.StorageBackend` instead.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Iterable

import config
from utils.logger import get_logger

logger = get_logger(__name__)


def ensure_dir(path: Path) -> Path:
    """Create `path` (and parents) if missing. Returns the path."""
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_supported(path: Path) -> bool:
    """Return True if the file extension is in `config.SUPPORTED_EXTENSIONS`."""
    return path.suffix.lower() in config.SUPPORTED_EXTENSIONS


def iter_supported(folder: Path) -> Iterable[Path]:
    """Yield every supported file under `folder` (recursive)."""
    for p in folder.rglob("*"):
        if p.is_file() and is_supported(p):
            yield p


def file_sha256(path: Path, *, chunk: int = 1 << 20) -> str:
    """Stream a SHA-256 hash of the file's bytes.

    Used by the Phase 1 deduplicator for exact-duplicate detection.
    """
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            hasher.update(block)
    return hasher.hexdigest()


def safe_filename(name: str) -> str:
    """Strip filesystem-unsafe characters from `name`.

    Keeps alphanumerics, dot, dash, underscore, and space; collapses runs of
    whitespace to single underscores.
    """
    keep = "._- "
    cleaned = "".join(c if c.isalnum() or c in keep else "_" for c in name)
    return "_".join(cleaned.split())


def copy_file(src: Path, dst: Path, *, overwrite: bool = False) -> Path:
    """Copy `src` to `dst`, creating parent dirs. Refuses overwrite by default."""
    if dst.exists() and not overwrite:
        raise FileExistsError(dst)
    ensure_dir(dst.parent)
    shutil.copy2(src, dst)
    return dst


def format_filename(
    candidate_id: str,
    candidate_name: str,
    document_type: str,
    *,
    extension: str = ".pdf",
) -> str:
    """Render the canonical output filename per `config.FILE_NAMING_PATTERN`."""
    base = config.FILE_NAMING_PATTERN.format(
        candidate_id=safe_filename(candidate_id),
        candidate_name=safe_filename(candidate_name),
        document_type=safe_filename(document_type),
    )
    # The pattern hardcodes `.pdf`; allow callers to swap extension.
    if not base.endswith(extension):
        base = Path(base).with_suffix(extension).name
    return base
