"""File discovery and text extraction for PDF and Word documents.

This module is responsible only for turning a file on disk into plain text.
It knows nothing about Claude or reports - that keeps it easy to test and to
extend with new file types later.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import List

from pypdf import PdfReader
from pypdf.errors import PdfReadError
import docx  # python-docx

from config import SUPPORTED_EXTENSIONS
from utils.logger import get_logger

logger = get_logger(__name__)


class FileReadError(Exception):
    """Raised when a document's text cannot be extracted."""


@dataclass
class RawDocument:
    """A single file that has been located and read from disk."""

    path: Path
    filename: str
    text: str
    char_count: int


def discover_files(folder_path: Path, recursive: bool = False) -> List[Path]:
    """Return every supported document under ``folder_path``.

    Raises FileNotFoundError / NotADirectoryError if the path is invalid so
    the caller can surface a clear message instead of returning an empty list.
    """
    if not folder_path.exists():
        raise FileNotFoundError(f"Folder does not exist: {folder_path}")
    if not folder_path.is_dir():
        raise NotADirectoryError(f"Not a folder: {folder_path}")

    pattern = "**/*" if recursive else "*"
    files = [
        p
        for p in folder_path.glob(pattern)
        if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    ]
    files.sort()
    logger.info("Discovered %d supported file(s) in %s (recursive=%s)", len(files), folder_path, recursive)
    return files


def read_pdf(path: Path) -> str:
    """Extract text from a PDF file, page by page."""
    try:
        reader = PdfReader(str(path))
    except (PdfReadError, OSError) as exc:
        raise FileReadError(f"Could not open PDF: {exc}") from exc

    if reader.is_encrypted:
        try:
            reader.decrypt("")  # try an empty password before giving up
        except Exception as exc:
            raise FileReadError(f"PDF is password-protected: {exc}") from exc

    pages_text = []
    for page_number, page in enumerate(reader.pages, start=1):
        try:
            pages_text.append(page.extract_text() or "")
        except Exception as exc:
            logger.warning("Failed to extract text from page %d of %s: %s", page_number, path.name, exc)
            pages_text.append("")

    text = "\n\n".join(pages_text).strip()
    if not text:
        raise FileReadError("No extractable text found (the PDF may be scanned images without OCR).")
    return text


def read_docx(path: Path) -> str:
    """Extract text from a Word (.docx) file, including tables."""
    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise FileReadError(f"Could not open Word document: {exc}") from exc

    parts = [p.text for p in document.paragraphs if p.text.strip()]

    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))

    text = "\n".join(parts).strip()
    if not text:
        raise FileReadError("No extractable text found in the Word document.")
    return text


def read_file(path: Path) -> RawDocument:
    """Dispatch to the right reader based on file extension.

    Raises FileReadError (or ValueError for unsupported extensions) on
    failure - callers are expected to catch these per-file so one bad
    document doesn't stop the whole batch.
    """
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        text = read_pdf(path)
    elif suffix in (".docx", ".doc"):
        if suffix == ".doc":
            raise FileReadError(
                "Legacy .doc format is not supported - please convert to .docx."
            )
        text = read_docx(path)
    else:
        raise ValueError(f"Unsupported file extension: {suffix}")

    logger.debug("Read %s (%d characters)", path.name, len(text))
    return RawDocument(path=path, filename=path.name, text=text, char_count=len(text))
