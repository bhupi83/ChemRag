"""Shared logging configuration for the Chemistry Document Analyzer.

All modules call ``get_logger(__name__)`` to obtain a logger that writes to
both the console and a rotating log file under ``logs/app.log``.
"""

import logging
from logging.handlers import RotatingFileHandler

from config import LOG_DIR, LOG_FILE

_CONFIGURED = False


def _configure_root() -> None:
    global _CONFIGURED
    if _CONFIGURED:
        return

    LOG_DIR.mkdir(parents=True, exist_ok=True)

    root = logging.getLogger("chem_doc_analyzer")
    root.setLevel(logging.DEBUG)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)

    root.addHandler(file_handler)
    root.addHandler(console_handler)
    root.propagate = False

    _CONFIGURED = True


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced logger under the shared 'chem_doc_analyzer' tree."""
    _configure_root()
    return logging.getLogger(f"chem_doc_analyzer.{name}")
