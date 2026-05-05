"""Stage 4b — Ollama-backed document-type classifier.

Called by the orchestrator only when ``rule_engine.classify`` returns
confidence below ``config.CONFIDENCE_THRESHOLD``.
"""
from __future__ import annotations

import json
import time
from typing import Any

import requests

import config
from pipeline.rule_engine import ClassificationDecision
from utils.logger import get_logger
from utils.text_utils import chunk_text, clean_text

logger = get_logger(__name__)

_GENERATE_URL = f"{config.OLLAMA_BASE_URL}/api/generate"
_TAGS_URL = f"{config.OLLAMA_BASE_URL}/api/tags"


# ─────────────────────────────────────────────────────────────────────────────
# Public API
# ─────────────────────────────────────────────────────────────────────────────

def classify_document(
    text: str,
    *,
    model: str = config.DEFAULT_MODEL,
    timeout: int = config.OLLAMA_TIMEOUT,
) -> ClassificationDecision:
    """Classify ``text`` via a local Ollama model.

    Inputs
    ------
    text
        Plain text to classify.  If longer than ``config.MAX_CHUNK_SIZE``
        the first chunk is used (most diagnostic content is near the top).
    model
        Ollama model name.
    timeout
        Per-request timeout in seconds.

    Outputs
    -------
    ClassificationDecision
        ``document_type`` in ``config.DOCUMENT_TYPES`` or "Unknown".
        ``confidence`` clamped to [0.0, 1.0].
        ``reasoning`` short justification from the model.

    Phase 1
        Single-model call to ``config.DEFAULT_MODEL``.
    """
    chunks = chunk_text(clean_text(text))
    excerpt = chunks[0] if chunks else ""

    prompt = _build_prompt(excerpt)
    t0 = time.monotonic()

    try:
        resp = requests.post(
            _GENERATE_URL,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        raw = resp.json().get("response", "")
    except requests.exceptions.Timeout:
        logger.warning("Ollama timeout after %ds for model %s", timeout, model)
        return _safe_default("Ollama request timed out")
    except Exception as exc:
        logger.error("Ollama request failed: %s", exc)
        return _safe_default(f"Ollama unavailable: {exc}")

    latency = time.monotonic() - t0
    logger.info(
        "Ollama model=%s input_len=%d latency=%.2fs",
        model, len(excerpt), latency,
    )

    return _parse_response(raw)


def health_check(*, model: str = config.DEFAULT_MODEL) -> bool:
    """Return True if the Ollama daemon is reachable."""
    try:
        resp = requests.get(_TAGS_URL, timeout=5)
        return resp.status_code == 200
    except Exception:
        return False


def list_available_models() -> list[str]:
    """Query the Ollama daemon for installed models.

    Phase 2 surfaces this in a UI picker.  Returns empty list if unreachable.
    """
    # PHASE 2: Implement this in Prompt 2
    raise NotImplementedError("list_available_models is implemented in Phase 2")


# ─────────────────────────────────────────────────────────────────────────────
# Internals
# ─────────────────────────────────────────────────────────────────────────────

def _build_prompt(text: str) -> str:
    """Render the document-type classification prompt."""
    doc_types_str = "\n".join(f"- {t}" for t in config.DOCUMENT_TYPES)
    return f"""You are a BGV document classifier for an HR system.
Analyze the document excerpt below and identify its type.

Return ONLY a valid JSON object. No explanation. No markdown. No preamble.

Allowed document types:
{doc_types_str}

Document text excerpt:
{text}

JSON output format:
{{
  "document_type": "<exact type from the allowed list, or Unknown>",
  "confidence": <float between 0.0 and 1.0>,
  "reason": "<one sentence explanation>"
}}"""


def _parse_response(raw: str) -> ClassificationDecision:
    """Extract JSON from the model output and validate it."""
    raw = raw.strip()

    # Strip markdown code fences if present
    for fence in ("```json", "```"):
        if raw.startswith(fence):
            raw = raw[len(fence):]
    if raw.endswith("```"):
        raw = raw[:-3]

    # Find the first JSON object in the response
    brace_start = raw.find("{")
    brace_end = raw.rfind("}") + 1
    if brace_start == -1 or brace_end == 0:
        logger.warning("No JSON object found in Ollama response")
        return _safe_default("No JSON in response")

    try:
        parsed: dict[str, Any] = json.loads(raw[brace_start:brace_end])
    except json.JSONDecodeError as exc:
        logger.warning("JSON decode error: %s | raw=%s", exc, raw[:200])
        return _safe_default("JSON parse error")

    doc_type = str(parsed.get("document_type", "Unknown")).strip()
    if doc_type not in config.DOCUMENT_TYPES:
        doc_type = "Unknown"

    try:
        confidence = float(parsed.get("confidence", 0.0))
        confidence = max(0.0, min(1.0, confidence))
    except (TypeError, ValueError):
        confidence = 0.0

    reasoning = str(parsed.get("reason", "")).strip()

    logger.info("AI classified → %s (conf=%.2f)", doc_type, confidence)
    return ClassificationDecision(
        document_type=doc_type,
        confidence=confidence,
        matched_rules=[],
        reasoning=reasoning,
    )


def _safe_default(reason: str) -> ClassificationDecision:
    return ClassificationDecision(
        document_type="Unknown",
        confidence=0.0,
        matched_rules=[],
        reasoning=reason,
    )
