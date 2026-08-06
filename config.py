"""Central configuration and constants for the Chemistry Document Analyzer."""

from pathlib import Path

# --- Directories ---
BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"

# --- Supported file types ---
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".doc"}

# --- Claude models available in the UI ---
AVAILABLE_MODELS = {
    "Claude Opus 5 (most capable, recommended)": "claude-opus-5",
    "Claude Sonnet 5 (faster, cheaper)": "claude-sonnet-5",
    "Claude Haiku 4.5 (fastest, simplest tasks)": "claude-haiku-4-5",
}
DEFAULT_MODEL_LABEL = "Claude Opus 5 (most capable, recommended)"

EFFORT_LEVELS = ["low", "medium", "high", "xhigh", "max"]
DEFAULT_EFFORT = "high"

# --- Analysis limits ---
# Rough heuristic: ~4 characters per token. Leave generous headroom under the
# 1M token context window for the system prompt, user prompt, and response.
MAX_SAFE_CHARS = 2_500_000  # ~625k tokens, well under the 1M context window

DEFAULT_SYSTEM_PROMPT = (
    "You are an expert chemistry research assistant. You analyze chemistry-related "
    "documents (papers, reports, safety data sheets, lab notes, patents, etc.) with "
    "scientific precision. Base every statement strictly on the document content "
    "provided. If the document does not contain enough information to answer part "
    "of the request, say so explicitly instead of guessing. Structure your response "
    "clearly with headings or bullet points where helpful."
)
