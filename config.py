"""Central configuration for the BGV pipeline.

All tunables, paths, and phase feature flags live here. Modules should import
this as `from bgv_system import config` (or `import config` when run from the
package root) and read values at call time so flags can be toggled without
restarts in interactive sessions.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Final

# =============================================================================
# Paths
# =============================================================================
ROOT_DIR: Final[Path] = Path(__file__).resolve().parent
DATA_DIR: Final[Path] = ROOT_DIR / "data"
INPUT_DIR: Final[Path] = DATA_DIR / "input"
OUTPUT_DIR: Final[Path] = DATA_DIR / "output"
WORK_DIR: Final[Path] = DATA_DIR / "work"
LOG_DIR: Final[Path] = ROOT_DIR / "logs"

# =============================================================================
# Ollama / local AI
# =============================================================================
OLLAMA_BASE_URL: Final[str] = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
DEFAULT_MODEL: Final[str] = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
FALLBACK_MODELS: Final[list[str]] = ["llama3.1:8b", "mistral:7b", "gemma2:8b"]
OLLAMA_TIMEOUT: Final[int] = 30  # seconds per request
MAX_CHUNK_SIZE: Final[int] = 1500  # chars sent to Ollama per call

# =============================================================================
# Confidence thresholds
# =============================================================================
CONFIDENCE_THRESHOLD: Final[float] = 0.70   # below this -> review queue (P3)
AUTO_ACCEPT_THRESHOLD: Final[float] = 0.90  # at/above this -> no human check

# =============================================================================
# Document types (canonical labels)
# =============================================================================
DOCUMENT_TYPES: Final[list[str]] = [
    "Aadhaar",
    "PAN",
    "Passport",
    "Degree",
    "Resume",
    "Experience Letter",
    "Payslip",
    "Bank Statement",
    "Photo",
    "Address Proof",
]

# =============================================================================
# File support
# =============================================================================
SUPPORTED_EXTENSIONS: Final[list[str]] = [".pdf", ".jpg", ".jpeg", ".png", ".docx"]
FILE_NAMING_PATTERN: Final[str] = "{candidate_id}_{candidate_name}_{document_type}.pdf"

# =============================================================================
# OCR (Phase 1 basic, Phase 2 enhanced)
# =============================================================================
TESSERACT_CMD: Final[str | None] = os.getenv("TESSERACT_CMD")  # set if not on PATH
OCR_LANGUAGES: Final[str] = "eng"
OCR_DPI: Final[int] = 300

# =============================================================================
# Deduplication
# =============================================================================
PERCEPTUAL_HASH_THRESHOLD: Final[int] = 5      # phash hamming distance (P2)
SEMANTIC_SIM_THRESHOLD: Final[float] = 0.92    # cosine sim cutoff (P2)

# =============================================================================
# Google Drive (Phase 2)
# =============================================================================
GDRIVE_CREDENTIALS_FILE: Final[Path] = ROOT_DIR / "credentials" / "gdrive_oauth.json"
GDRIVE_TOKEN_FILE: Final[Path] = ROOT_DIR / "credentials" / "gdrive_token.json"
GDRIVE_SCOPES: Final[list[str]] = ["https://www.googleapis.com/auth/drive"]

# =============================================================================
# Review / audit / webhooks (Phase 3)
# =============================================================================
REVIEW_DB_URL: Final[str] = os.getenv("REVIEW_DB_URL", f"sqlite:///{DATA_DIR / 'review.db'}")
AUDIT_DB_URL: Final[str] = os.getenv("AUDIT_DB_URL", f"sqlite:///{DATA_DIR / 'audit.db'}")
WEBHOOK_URL: Final[str | None] = os.getenv("BGV_WEBHOOK_URL")
WEBHOOK_TIMEOUT: Final[int] = 10

# =============================================================================
# Feature flags  -  flip these to activate phase capabilities
# =============================================================================
# Phase 2
ENABLE_GOOGLE_DRIVE: bool = False
ENABLE_ADVANCED_DEDUP: bool = False
ENABLE_MULTI_MODEL: bool = False

# Phase 3
ENABLE_REVIEW_QUEUE: bool = False
ENABLE_AUDIT_LOG: bool = False
ENABLE_WEBHOOKS: bool = False

# =============================================================================
# Logging
# =============================================================================
LOG_LEVEL: Final[str] = os.getenv("LOG_LEVEL", "INFO")
LOG_FORMAT: Final[str] = "%(asctime)s | %(levelname)-7s | %(name)s | %(message)s"
