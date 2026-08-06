"""Shared result types used by both analysis backends (API and Claude Code CLI)."""

from dataclasses import dataclass
from typing import Optional


class ClaudeAnalysisError(Exception):
    """Raised when a document could not be analyzed for any reason."""


@dataclass
class AnalysisResult:
    filename: str
    analysis: Optional[str]
    error: Optional[str] = None
    model_used: Optional[str] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None
