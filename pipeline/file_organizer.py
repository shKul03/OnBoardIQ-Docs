"""Stage 6 — rename and place organized files.

Writes every non-duplicate document to its canonical destination path via
the injected StorageBackend, with optional PDF page extraction for segmented
multi-document files.
"""
from __future__ import annotations

import io
import re
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

import config
from utils.file_utils import safe_filename
from utils.logger import get_logger

if TYPE_CHECKING:
    from pipeline.orchestrator import DocumentRecord
    from integrations.storage_base import StorageBackend

logger = get_logger(__name__)


def organize(
    documents: list["DocumentRecord"],
    *,
    storage: "StorageBackend",
    output_folder: str,
) -> list["DocumentRecord"]:
    """Copy each non-duplicate document to its canonical destination.

    Folder layout::

        <output_folder>/
          <CandidateID>_<CandidateName>/
            <CandidateID>_<CandidateName>_<DocumentType>.<ext>
          _Unmatched/          (no candidate)
          _Duplicates/         (duplicate files, for reference)

    Populates ``doc.output_path`` for every processed document.
    """
    # Ensure output root exists
    storage.create_folder(output_folder)
    storage.create_folder(str(PurePosixPath(output_folder) / "_Unmatched"))
    storage.create_folder(str(PurePosixPath(output_folder) / "_Duplicates"))

    for doc in documents:
        try:
            _place_document(doc, storage=storage, output_folder=output_folder)
        except Exception as exc:
            logger.error("organize failed for %s: %s", doc.source_path, exc)
            doc.error = str(exc)

    return documents


# ─────────────────────────────────────────────────────────────────────────────

def _place_document(
    doc: "DocumentRecord",
    *,
    storage: "StorageBackend",
    output_folder: str,
) -> None:
    """Compute destination path and copy the document."""
    src_path = doc.source_path
    suffix = Path(src_path).suffix.lower()

    # --- Determine folder and filename ---
    if doc.is_duplicate:
        folder = str(PurePosixPath(output_folder) / "_Duplicates")
        filename = _build_filename(doc, suffix=suffix)
    elif doc.candidate is None:
        folder = str(PurePosixPath(output_folder) / "_Unmatched")
        filename = Path(src_path).name
    else:
        cid = safe_filename(doc.candidate.candidate_id)
        cname = safe_filename(doc.candidate.candidate_name)
        folder = str(PurePosixPath(output_folder) / f"{cid}_{cname}")
        filename = _build_filename(doc, suffix=suffix)

    storage.create_folder(folder)
    dest = str(PurePosixPath(folder) / filename)

    # --- Read source bytes ---
    data = storage.read_file(src_path)

    # --- Transform bytes if needed ---
    if suffix == ".pdf" and doc.page_range:
        data = _extract_pdf_pages(data, doc.page_range[0], doc.page_range[1])
    elif suffix in (".jpg", ".jpeg", ".png"):
        data = _image_to_pdf(data)
        dest = str(PurePosixPath(folder) / Path(filename).with_suffix(".pdf").name)
    # DOCX: kept as-is for PoC (no conversion to PDF)

    storage.write_file(dest, data)
    doc.output_path = dest
    logger.debug("organized %s → %s", Path(src_path).name, dest)


def _build_filename(doc: "DocumentRecord", *, suffix: str) -> str:
    """Render the canonical output filename."""
    if doc.candidate:
        cid = safe_filename(doc.candidate.candidate_id)
        cname = safe_filename(doc.candidate.candidate_name)
        dtype = safe_filename(doc.document_type or "Unknown")
        base = config.FILE_NAMING_PATTERN.format(
            candidate_id=cid,
            candidate_name=cname,
            document_type=dtype,
        )
        # Keep original extension if not PDF (e.g. .docx)
        if suffix != ".pdf":
            base = str(Path(base).with_suffix(suffix))
    else:
        base = Path(doc.source_path).name

    # Append segment index to avoid collisions from multi-doc PDFs
    if doc.segment_id:
        stem, ext = base.rsplit(".", 1) if "." in base else (base, "")
        base = f"{stem}_{doc.segment_id[:6]}.{ext}" if ext else f"{stem}_{doc.segment_id[:6]}"

    return base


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
