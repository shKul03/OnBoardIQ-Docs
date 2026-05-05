"""Phase 2 storage backend: Google Drive.

Implements `StorageBackend` against the Drive v3 API. Only activated when
`config.ENABLE_GOOGLE_DRIVE` is True; until then this module is import-safe
but every method raises `NotImplementedError`.

Implementation notes for Phase 2
--------------------------------
- Auth: OAuth installed-app flow using `config.GDRIVE_CREDENTIALS_FILE` and
  caching tokens in `config.GDRIVE_TOKEN_FILE`.
- Folder ids: paths must be translated to Drive folder ids; cache the
  mapping for the duration of a run.
- Uploads: use resumable uploads for files > a few MB.
- Listing: page through `files.list` with `q="'<folder_id>' in parents"`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import config
from integrations.storage_base import StorageBackend
from utils.logger import get_logger

logger = get_logger(__name__)


class GoogleDriveStorage(StorageBackend):
    """Google Drive implementation of `StorageBackend`.

    Parameters
    ----------
    root_folder_id
        The Drive folder id treated as the root. All POSIX-style paths
        are resolved relative to this folder.
    credentials_file
        Path to the OAuth client-secret JSON. Defaults to
        `config.GDRIVE_CREDENTIALS_FILE`.
    """

    def __init__(
        self,
        root_folder_id: str,
        credentials_file: Path | None = None,
    ) -> None:
        if not config.ENABLE_GOOGLE_DRIVE:
            raise RuntimeError(
                "GoogleDriveStorage requires config.ENABLE_GOOGLE_DRIVE=True"
            )
        self.root_folder_id = root_folder_id
        self.credentials_file = credentials_file or config.GDRIVE_CREDENTIALS_FILE
        # PHASE 2: build authorized service client here
        # self._service = self._build_service()
        self._service: Any = None

    # ---- StorageBackend surface -------------------------------------------

    def list_files(self, folder: str) -> list[str]:
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError("GoogleDriveStorage.list_files is implemented in Phase 2")

    def read_file(self, path: str) -> bytes:
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError("GoogleDriveStorage.read_file is implemented in Phase 2")

    def write_file(self, path: str, content: bytes) -> None:
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError("GoogleDriveStorage.write_file is implemented in Phase 2")

    def create_folder(self, path: str) -> None:
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError("GoogleDriveStorage.create_folder is implemented in Phase 2")

    def file_exists(self, path: str) -> bool:
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError("GoogleDriveStorage.file_exists is implemented in Phase 2")

    # ---- internals (Phase 2) ----------------------------------------------

    def _build_service(self) -> Any:
        """Construct an authorized Drive v3 service client.

        Phase 2: handles OAuth refresh, persists tokens to
        `config.GDRIVE_TOKEN_FILE`, and returns
        `googleapiclient.discovery.build("drive", "v3", credentials=...)`.
        """
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError

    def _resolve_path_to_id(self, path: str) -> str:
        """Translate a POSIX-style path into a Drive file/folder id.

        Walks the segments under `self.root_folder_id`, caching results.
        """
        # PHASE 2: Implement this in Prompt 2
        raise NotImplementedError
