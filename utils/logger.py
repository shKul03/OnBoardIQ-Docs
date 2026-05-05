"""Logger factory used by every module.

Usage
-----
    from utils.logger import get_logger
    logger = get_logger(__name__)
    logger.info("hello")

Centralizing logger creation keeps formatting, levels, and (in P3) audit
sinks consistent across the pipeline.
"""
from __future__ import annotations

import logging
from logging import Logger
from pathlib import Path

import config

_CONFIGURED: bool = False


def _configure_root() -> None:
    """Configure the root logger once per process."""
    global _CONFIGURED
    if _CONFIGURED:
        return

    config.LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger()
    root.setLevel(config.LOG_LEVEL)

    formatter = logging.Formatter(config.LOG_FORMAT)

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root.addHandler(stream_handler)

    file_handler = logging.FileHandler(
        config.LOG_DIR / "bgv_system.log", encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    _CONFIGURED = True


def get_logger(name: str) -> Logger:
    """Return a module-scoped logger with shared formatting.

    Parameters
    ----------
    name
        Typically `__name__` of the calling module.
    """
    _configure_root()
    return logging.getLogger(name)


def set_log_file(path: Path) -> None:
    """Add an additional file sink (e.g. per-run log).

    Phase 3: the audit log subsystem may also call this to mirror events
    into a tamper-evident sink. Until then it's a convenience for runs.
    """
    _configure_root()
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter(config.LOG_FORMAT))
    logging.getLogger().addHandler(handler)
