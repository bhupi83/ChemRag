"""Orchestrates turning a folder of files into ready-to-analyze documents.

Sits between file_reader (raw text extraction) and claude_client (analysis):
it discovers files, reads them, and applies size safety checks so an
oversized document is flagged rather than silently truncated or sent in a
request that would fail.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

from config import MAX_SAFE_CHARS
from modules.file_reader import FileReadError, discover_files, read_file
from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ProcessedDocument:
    """A file that has gone through discovery and text extraction.

    ``error`` is set (and ``text`` left empty) when the file could not be
    read at all. ``oversized`` is set when the file was read successfully
    but exceeds the safe size limit for a single analysis request - the
    caller must decide how to handle it (the UI surfaces this explicitly
    rather than truncating silently).
    """

    path: Path
    filename: str
    text: str = ""
    char_count: int = 0
    error: Optional[str] = None
    oversized: bool = False


@dataclass
class DiscoveryResult:
    documents: List[ProcessedDocument] = field(default_factory=list)
    folder: Optional[Path] = None


def process_folder(folder_path: Path, recursive: bool = False) -> DiscoveryResult:
    """Discover and read every supported document in ``folder_path``.

    Raises FileNotFoundError / NotADirectoryError if the folder itself is
    invalid. Per-file read failures are captured on the ProcessedDocument
    instead of raising, so one bad file never aborts the whole batch.
    """
    files = discover_files(folder_path, recursive=recursive)
    results: List[ProcessedDocument] = []

    for path in files:
        try:
            raw = read_file(path)
        except (FileReadError, ValueError) as exc:
            logger.warning("Skipping %s: %s", path.name, exc)
            results.append(ProcessedDocument(path=path, filename=path.name, error=str(exc)))
            continue
        except Exception as exc:  # noqa: BLE001 - surface unexpected errors per-file, don't crash the batch
            logger.exception("Unexpected error reading %s", path.name)
            results.append(ProcessedDocument(path=path, filename=path.name, error=f"Unexpected error: {exc}"))
            continue

        oversized = raw.char_count > MAX_SAFE_CHARS
        if oversized:
            logger.warning(
                "%s is %d characters, exceeding the safe limit of %d - flagging as oversized",
                path.name, raw.char_count, MAX_SAFE_CHARS,
            )

        results.append(
            ProcessedDocument(
                path=path,
                filename=path.name,
                text=raw.text,
                char_count=raw.char_count,
                oversized=oversized,
            )
        )

    return DiscoveryResult(documents=results, folder=folder_path)
