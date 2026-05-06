"""Stage 6 — rename and place organised files.

Routes every document to a subfolder determined by its ``match_status``
(set by the document-centric matching loop in the orchestrator):

    matched          → <dest>/<CandID>_<CandName>/
    needs_review     → <dest>/_NeedsReview/
    wrong_person     → <dest>/_WrongPerson/
    unknown_document → <dest>/_UnknownDocuments/
    duplicate        → <dest>/<CandID>_<CandName>/_Duplicates/
    error            → <dest>/_Errors/

Filenames for ``needs_review`` and ``wrong_person`` include the status as a
suffix so HR can see the flag at a glance without opening the file.
"""
from __future__ import annotations

import io
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import config
from utils.file_utils import safe_filename
from utils.logger import get_logger

if TYPE_CHECKING:
    from pipeline.orchestrator import DocumentRecord
    from integrations.storage_base import StorageBackend

logger = get_logger(__name__)

# Subfolders for each non-matched status
_STATUS_SUBFOLDERS: dict[str, str] = {
    "needs_review":     "_NeedsReview",
    "wrong_person":     "_WrongPerson",
    "unknown_document": "_UnknownDocuments",
    "error":            "_Errors",
}


def organize(
    documents: list["DocumentRecord"],
    *,
    storage: "StorageBackend",
    output_folder: str,
) -> list["DocumentRecord"]:
    """Copy every document to its destination folder, routing by match_status.

    Signature is unchanged from the Phase 1 scaffold.
    Populates ``doc.output_path`` for every successfully processed document.
    """
    # Pre-create all top-level routing folders
    storage.create_folder(output_folder)
    for subfolder in _STATUS_SUBFOLDERS.values():
        storage.create_folder(str(PurePosixPath(output_folder) / subfolder))

    for doc in documents:
        try:
            _place_document(doc, storage=storage, output_folder=output_folder)
        except Exception as exc:
            logger.error("organize failed for %s: %s", doc.source_path, exc)
            doc.error = str(exc)

    return documents


# ─────────────────────────────────────────────────────────────────────────────
# Routing logic
# ─────────────────────────────────────────────────────────────────────────────

def _place_document(
    doc: "DocumentRecord",
    *,
    storage: "StorageBackend",
    output_folder: str,
) -> None:
    """Compute the destination folder + filename, then write the file."""
    src_path = doc.source_path
    suffix = Path(src_path).suffix.lower()
    status = doc.match_status or ("duplicate" if doc.is_duplicate else "unknown_document")

    # ── Destination folder ──────────────────────────────────────────────────
    if status == "matched":
        folder = _candidate_subfolder(doc, output_folder)
    elif status == "duplicate":
        folder = str(
            PurePosixPath(_candidate_subfolder(doc, output_folder)) / "_Duplicates"
        )
    elif status in _STATUS_SUBFOLDERS:
        folder = str(PurePosixPath(output_folder) / _STATUS_SUBFOLDERS[status])
    else:
        # Fallback: treat any unrecognised status as unknown
        folder = str(PurePosixPath(output_folder) / "_UnknownDocuments")

    storage.create_folder(folder)

    # ── Filename ────────────────────────────────────────────────────────────
    filename = _build_filename(doc, suffix=suffix, status=status)

    # ── Read + transform source bytes ───────────────────────────────────────
    data = storage.read_file(src_path)

    if suffix == ".pdf" and doc.page_range:
        data = _extract_pdf_pages(data, doc.page_range[0], doc.page_range[1])
    elif suffix in (".jpg", ".jpeg", ".png"):
        data = _image_to_pdf(data)
        filename = Path(filename).with_suffix(".pdf").name

    dest = str(PurePosixPath(folder) / filename)
    storage.write_file(dest, data)
    doc.output_path = dest
    logger.debug("organized [%s] %s → %s", status, Path(src_path).name, dest)


def _candidate_subfolder(doc: "DocumentRecord", output_folder: str) -> str:
    """Return the per-candidate folder path.  Falls back to _Unmatched."""
    if doc.candidate:
        cid = safe_filename(doc.candidate.candidate_id)
        cname = safe_filename(doc.candidate.candidate_name)
        return str(PurePosixPath(output_folder) / f"{cid}_{cname}")
    # candidate is None when status is not matched/needs_review
    return str(PurePosixPath(output_folder) / "_Unmatched")


def _build_filename(doc: "DocumentRecord", *, suffix: str, status: str) -> str:
    """Render the canonical output filename, with status suffix when relevant."""
    # Base name from config pattern
    if doc.candidate:
        cid = safe_filename(doc.candidate.candidate_id)
        cname = safe_filename(doc.candidate.candidate_name)
        dtype = safe_filename(doc.document_type or "Unknown")
        base = config.FILE_NAMING_PATTERN.format(
            candidate_id=cid,
            candidate_name=cname,
            document_type=dtype,
        )
        if suffix != ".pdf":
            base = str(Path(base).with_suffix(suffix))
    else:
        # No candidate — use a descriptive fallback
        dtype = safe_filename(doc.document_type or "unknown")
        base = f"unknown_{dtype}{suffix}"

    # Strip the hardcoded .pdf extension if original is not PDF
    stem = Path(base).stem
    ext = Path(base).suffix or suffix

    # Append segment id to prevent collisions from multi-doc PDFs
    if doc.segment_id:
        stem = f"{stem}_{doc.segment_id[:6]}"

    # Append match_status suffix for review / wrong-person files
    if status in ("needs_review", "wrong_person"):
        stem = f"{stem}_{status}"

    return f"{stem}{ext}"


# ─────────────────────────────────────────────────────────────────────────────
# Byte transforms (unchanged)
# ─────────────────────────────────────────────────────────────────────────────

def _extract_pdf_pages(data: bytes, start: int, end: int) -> bytes:
    """Extract page range [start, end] (1-indexed, inclusive) from a PDF."""
    try:
        from pypdf import PdfReader, PdfWriter

        reader = PdfReader(io.BytesIO(data))
        writer = PdfWriter()
        for page_num in range(start - 1, end):
            if page_num < len(reader.pages):
                writer.add_page(reader.pages[page_num])
        buf = io.BytesIO()
        writer.write(buf)
        return buf.getvalue()
    except Exception as exc:
        logger.warning("PDF page extraction failed (%s), using full file", exc)
        return data


def _image_to_pdf(data: bytes) -> bytes:
    """Convert an image to a single-page PDF via Pillow."""
    try:
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGB")
        elif img.mode == "RGBA":
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])
            img = background
        buf = io.BytesIO()
        img.save(buf, format="PDF")
        return buf.getvalue()
    except Exception as exc:
        logger.warning("image→PDF conversion failed (%s), using raw bytes", exc)
        return data
