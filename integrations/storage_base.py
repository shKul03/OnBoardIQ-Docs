"""Abstract storage backend.

All file IO performed by the pipeline goes through `StorageBackend` so the
core has no idea whether bytes live on a local disk, in Google Drive, or
elsewhere. Phase 1 wires `LocalStorage`; Phase 2 adds `GoogleDriveStorage`.

Conventions
-----------
- Paths are POSIX-style strings (forward slashes), even on Windows.
  Concrete backends translate to their native form internally.
- A "folder" is also represented as a path string.
- Methods raise `FileNotFoundError` for missing reads and `FileExistsError`
  for writes that would clobber when `overwrite=False`.
"""
from __future__ import annotations

from abc import ABC, abstractmethod


class StorageBackend(ABC):
    """Interface every storage implementation must satisfy."""

    # --- discovery ----------------------------------------------------------

    @abstractmethod
    def list_files(self, folder: str) -> list[str]:
        """Return paths of every file directly inside `folder`.

        Parameters
        ----------
        folder
            POSIX-style path of the folder to list.

        Returns
        -------
        list[str]
            One entry per file (not subfolder), as POSIX paths.
        """

    @abstractmethod
    def file_exists(self, path: str) -> bool:
        """Return True if a file (not a folder) exists at `path`."""

    # --- read / write -------------------------------------------------------

    @abstractmethod
    def read_file(self, path: str) -> bytes:
        """Return the raw bytes at `path`. Raises FileNotFoundError if absent."""

    @abstractmethod
    def write_file(self, path: str, content: bytes) -> None:
        """Write `content` to `path`, creating parent folders as needed.

        Implementations should overwrite by default; if a particular backend
        cannot overwrite atomically, it must clearly document that.
        """

    @abstractmethod
    def create_folder(self, path: str) -> None:
        """Create folder `path` (and parents). Idempotent."""
