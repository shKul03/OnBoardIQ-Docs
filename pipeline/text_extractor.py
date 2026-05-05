"""Stage 2 — text extraction from PDF / image / DOCX.

Every public function returns a plain string that embeds page markers in the
form ``\\n[PAGE N]\\n`` so downstream stages can reconstruct page boundaries
without needing a separate data structure.

Phase 1: pdfplumber for digital PDFs, pdf2image + Tesseract for scanned pages,
         Pillow + Tesseract for images, python-docx for DOCX.
Phase 2: adds ``_preprocess_image_for_ocr`` (deskew / denoise / binarise).
"""
from __future__ import annotations

import io
from pathlib import Path

import config
from integrations.storage_base import StorageBackend
from utils.logger import get_logger

logger = get_logger(__name__)

_PAGE_MARKER = "\n[PAGE {n}]\n"
_MIN_TEXT_CHARS = 30  # below this → treat as scanned page


def extract_text(file_path: str, *, storage: StorageBackend) -> str:
    """Return cleaned plain-text content of the file at ``file_path``.

    Inputs
    ------
    file_path
        POSIX-style path inside ``storage``.
    storage
        Backend to read bytes from.

    Outputs
    -------
    str
        Multi-page text with ``[PAGE N]`` markers.  Empty string on
        unrecoverable error (error also written to the log).

    Phase 1
        Dispatch on extension; basic Tesseract for images / scanned PDFs.
    """
    try:
        data = storage.read_file(file_path)
    except Exception as exc:
        logger.error("cannot read %s: %s", file_path, exc)
        return ""

    suffix = Path(file_path).suffix.lower()

    try:
        if suffix == ".pdf":
            return _extract_pdf(data)
        if suffix in (".jpg", ".jpeg", ".png"):
            return _extract_image(data)
        if suffix == ".docx":
            return _extract_docx(data)
        logger.warning("unsupported extension %s for %s", suffix, file_path)
        return ""
    except Exception as exc:
        logger.error("extraction failed for %s: %s", file_path, exc)
        return _PAGE_MARKER.format(n=1) + f"[EXTRACTION ERROR: {exc}]"


# ─────────────────────────────────────────────────────────────────────────────
# Internal extractors
# ─────────────────────────────────────────────────────────────────────────────

def _extract_pdf(data: bytes) -> str:
    """Digital PDF → text via pdfplumber; scanned pages fall back to OCR."""
    import pdfplumber
    from pdf2image import convert_from_bytes

    pages_text: list[tuple[int, str]] = []

    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if pdf.metadata.get("Encrypt"):
                return _PAGE_MARKER.format(n=1) + "[ENCRYPTED PDF — CANNOT EXTRACT]"
            for i, page in enumerate(pdf.pages, start=1):
                text = (page.extract_text() or "").strip()
                pages_text.append((i, text))
    except Exception as exc:
        logger.error("pdfplumber failed: %s", exc)
        return _PAGE_MARKER.format(n=1) + f"[PDF ERROR: {exc}]"

    # Identify pages that need OCR (too little text)
    ocr_indices = [i for i, (_, t) in enumerate(pages_text) if len(t) < _MIN_TEXT_CHARS]

    if ocr_indices:
        try:
            images = convert_from_bytes(data, dpi=config.OCR_DPI)
            for idx in ocr_indices:
                pnum = pages_text[idx][0]
                if idx < len(images):
                    ocr_text = _ocr_pil_image(images[idx])
                    pages_text[idx] = (pnum, ocr_text)
        except Exception as exc:
            logger.warning("pdf2image/OCR fallback failed: %s", exc)

    return "".join(
        _PAGE_MARKER.format(n=pnum) + text for pnum, text in pages_text
    )


def _extract_image(data: bytes) -> str:
    """Single image → grayscale + sharpen + Tesseract OCR."""
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(data))
        text = _ocr_pil_image(img)
        return _PAGE_MARKER.format(n=1) + text
    except Exception as exc:
        logger.error("image OCR failed: %s", exc)
        return _PAGE_MARKER.format(n=1) + f"[IMAGE OCR ERROR: {exc}]"


def _extract_docx(data: bytes) -> str:
    """DOCX → text grouped into synthetic pages of ~500 words."""
    from docx import Document  # python-docx

    _WORDS_PER_PAGE = 500

    try:
        doc = Document(io.BytesIO(data))
    except Exception as exc:
        logger.error("python-docx failed: %s", exc)
        return _PAGE_MARKER.format(n=1) + f"[DOCX ERROR: {exc}]"

    all_paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    # Also pull text from tables
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                t = cell.text.strip()
                if t:
                    all_paragraphs.append(t)

    if not all_paragraphs:
        return _PAGE_MARKER.format(n=1) + "[EMPTY DOCUMENT]"

    # Group into synthetic pages
    pages: list[str] = []
    bucket: list[str] = []
    word_count = 0

    for para in all_paragraphs:
        bucket.append(para)
        word_count += len(para.split())
        if word_count >= _WORDS_PER_PAGE:
            pages.append("\n".join(bucket))
            bucket = []
            word_count = 0

    if bucket:
        pages.append("\n".join(bucket))

    return "".join(
        _PAGE_MARKER.format(n=i) + text for i, text in enumerate(pages, start=1)
    )


# ─────────────────────────────────────────────────────────────────────────────
# Shared OCR helper
# ─────────────────────────────────────────────────────────────────────────────

def _ocr_pil_image(img: "PIL.Image.Image") -> str:  # type: ignore[name-defined]
    """Preprocess a PIL image then run Tesseract."""
    from PIL import Image, ImageEnhance, ImageFilter
    import pytesseract

    if config.TESSERACT_CMD:
        pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

    # Ensure RGB then convert to greyscale
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    img = img.convert("L")
    img = img.filter(ImageFilter.SHARPEN)
    img = ImageEnhance.Contrast(img).enhance(2.0)

    return pytesseract.image_to_string(img, lang=config.OCR_LANGUAGES)


# ─────────────────────────────────────────────────────────────────────────────
# Phase 2 stub
# ─────────────────────────────────────────────────────────────────────────────

def _preprocess_image_for_ocr(data: bytes) -> bytes:
    """Phase 2 — deskew, denoise, binarise image bytes for Tesseract."""
    # PHASE 2: Implement this in Prompt 2
    raise NotImplementedError("Image OCR preprocessing arrives in Phase 2")
