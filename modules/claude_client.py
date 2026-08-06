"""Claude Code CLI integration for chemistry document analysis.

This app uses a local Claude Code CLI session (`claude -p`) instead of the
Anthropic API, so it works with a Claude Pro/Max subscription login and
does not require an Anthropic API key or the `anthropic` Python package.

Each call shells out to `claude -p --output-format json`, piping the
document text + prompt via stdin and disabling all tools (this is a plain
text-in/text-out analysis - no file/bash access is needed, which also
avoids permission prompts in a non-interactive run).

Caveats surfaced in the UI, not just here:
  - Usage draws on the Claude Pro/Max plan's rolling usage window, which is
    far more restrictive than API rate limits - a large batch can exhaust
    it partway through.
  - This only works on the machine where `claude` is installed and already
    logged in; it can't be deployed to a headless server.
  - `total_cost_usd` in Claude Code's output is an informational/accounting
    figure, not an actual per-token charge, when running under a
    subscription rather than an API key.
"""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from config import DEFAULT_SYSTEM_PROMPT
from modules.analysis_types import AnalysisResult, ClaudeAnalysisError
from utils.logger import get_logger

logger = get_logger(__name__)

DEFAULT_TIMEOUT_SECONDS = 600


def find_claude_executable() -> Optional[str]:
    """Best-effort search for a local Claude Code CLI executable.

    Checks PATH first (covers a standalone/npm install), then the bundled
    binary shipped inside the VS Code extension on Windows. Returns None if
    nothing is found - the caller should fall back to asking the user for
    an explicit path rather than guessing further.
    """
    for name in ("claude", "claude.exe", "claude.cmd"):
        found = shutil.which(name)
        if found:
            return found

    home = Path.home()
    search_roots = [
        home / ".vscode" / "extensions",
        home / ".vscode-insiders" / "extensions",
    ]
    for root in search_roots:
        if not root.exists():
            continue
        candidates = sorted(root.glob("anthropic.claude-code-*/resources/native-binary/claude.exe"))
        if candidates:
            # Glob sort on the version-suffixed folder name puts the
            # highest version last - good enough without a real semver parse.
            return str(candidates[-1])

    return None


def check_auth_status(executable_path: str) -> dict:
    """Run `claude auth status` and return the parsed JSON.

    Raises ClaudeAnalysisError if the executable can't be run or its output
    can't be parsed - callers should show this to the user before running
    a batch, not after the first document fails.
    """
    try:
        proc = subprocess.run(
            [executable_path, "auth", "status"],
            capture_output=True, text=True, encoding="utf-8", timeout=30,
        )
    except FileNotFoundError as exc:
        raise ClaudeAnalysisError(f"Claude Code executable not found at: {executable_path}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ClaudeAnalysisError("Timed out checking Claude Code authentication status.") from exc

    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise ClaudeAnalysisError(
            f"Could not parse `claude auth status` output: {proc.stdout or proc.stderr}"
        ) from exc


class ClaudeAnalyzer:
    """Analyzes documents via a local Claude Code CLI session (`claude -p`)."""

    def __init__(
        self,
        executable_path: str,
        model: Optional[str] = None,
        effort: str = "high",
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
        max_budget_usd: Optional[float] = None,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        self.executable_path = executable_path
        self.model = model
        self.effort = effort
        self.system_prompt = system_prompt
        self.max_budget_usd = max_budget_usd
        self.timeout_seconds = timeout_seconds
        # Run from a neutral scratch directory rather than the app's own
        # project folder, so Claude Code doesn't pull in this project's
        # CLAUDE.md / settings as unrelated context for a chemistry prompt.
        self._cwd = tempfile.gettempdir()

    def analyze_document(self, document_text: str, user_prompt: str, filename: str) -> AnalysisResult:
        """Analyze a single document's text against the user's prompt.

        Returns an AnalysisResult with ``analysis`` populated, or raises
        ClaudeAnalysisError - callers should catch it per-document so one
        failure doesn't abort the whole batch.
        """
        message_content = (
            f"{user_prompt}\n\n"
            f"--- BEGIN DOCUMENT: {filename} ---\n"
            f"{document_text}\n"
            f"--- END DOCUMENT: {filename} ---"
        )

        args = [
            self.executable_path,
            "-p",
            "--output-format", "json",
            "--tools", "",  # no tool access needed for plain-text analysis; also avoids permission prompts
            "--no-session-persistence",
            "--system-prompt", self.system_prompt,
            "--effort", self.effort,
        ]
        if self.model:
            args += ["--model", self.model]
        if self.max_budget_usd:
            args += ["--max-budget-usd", str(self.max_budget_usd)]

        try:
            proc = subprocess.run(
                args,
                input=message_content,
                capture_output=True,
                text=True,
                encoding="utf-8",
                cwd=self._cwd,
                timeout=self.timeout_seconds,
            )
        except FileNotFoundError as exc:
            raise ClaudeAnalysisError(
                f"Claude Code executable not found at: {self.executable_path}"
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise ClaudeAnalysisError(
                f"Claude Code timed out after {self.timeout_seconds}s analyzing {filename}."
            ) from exc

        if proc.stderr:
            logger.debug("claude stderr for %s: %s", filename, proc.stderr.strip())

        if proc.returncode != 0:
            raise ClaudeAnalysisError(
                f"Claude Code exited with code {proc.returncode}: "
                f"{(proc.stderr or proc.stdout or '').strip()[:500]}"
            )

        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise ClaudeAnalysisError(f"Could not parse Claude Code output: {proc.stdout[:500]}") from exc

        if payload.get("is_error"):
            raise ClaudeAnalysisError(
                f"Claude Code reported an error: {payload.get('result') or payload}"
            )

        analysis_text = (payload.get("result") or "").strip()
        if not analysis_text:
            raise ClaudeAnalysisError("Claude Code returned an empty response.")

        usage = payload.get("usage") or {}
        cost_usd = payload.get("total_cost_usd")
        logger.info(
            "Analyzed %s via Claude Code (input_tokens=%s, output_tokens=%s, cost_usd=%s)",
            filename, usage.get("input_tokens"), usage.get("output_tokens"), cost_usd,
        )

        return AnalysisResult(
            filename=filename,
            analysis=analysis_text,
            model_used=self.model or "Claude Code default",
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            cost_usd=cost_usd,
        )
