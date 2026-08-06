"""Chemistry Document Analyzer - Streamlit UI.

Lets a user point at a folder of PDF/Word chemistry documents, analyze each
one with Claude against a custom prompt, and export the results to Excel
and Word. All heavy lifting lives in modules/ - this file is just wiring
and presentation.

Analysis runs through a local Claude Code CLI session (`claude -p`) instead
of the Anthropic API - this works with a Claude Pro/Max subscription login
and needs no API key or `anthropic` package. See the caveats shown in the
sidebar (usage limits, machine-local only, cost is an estimate).
"""

from pathlib import Path

import streamlit as st

from config import (
    AVAILABLE_MODELS,
    DEFAULT_EFFORT,
    DEFAULT_MODEL_LABEL,
    DEFAULT_SYSTEM_PROMPT,
    EFFORT_LEVELS,
)
from modules.analysis_types import ClaudeAnalysisError
from modules.claude_client import ClaudeAnalyzer, check_auth_status, find_claude_executable
from modules.document_processor import process_folder
from modules.report_generator import ReportRow, build_excel_report, build_word_report
from utils.logger import get_logger

logger = get_logger("app")

st.set_page_config(page_title="Chemistry Document Analyzer", page_icon="🧪", layout="wide")

# --- Session state defaults ---
st.session_state.setdefault("discovery", None)
st.session_state.setdefault("results", None)
st.session_state.setdefault("last_prompt", "")
st.session_state.setdefault("claude_code_path", find_claude_executable() or "")


def reset_results() -> None:
    st.session_state.results = None


# --- Sidebar: connection & model settings ---
with st.sidebar:
    st.header("⚙️ Settings")

    st.caption(
        "Uses your local Claude Code CLI login (Pro/Max subscription usage), not an "
        "Anthropic API key. This only works on this machine, draws on your plan's "
        "usage limits (much lower than API rate limits for large batches), and "
        "reported cost is an estimate, not an actual per-token charge."
    )
    claude_code_path = st.text_input(
        "Path to `claude` executable",
        value=st.session_state.claude_code_path,
        help="Auto-detected if possible. Override if Claude Code is installed elsewhere.",
    )
    st.session_state.claude_code_path = claude_code_path

    if st.button("🔐 Check authentication", use_container_width=True):
        if not claude_code_path.strip():
            st.error("Enter the path to the `claude` executable first.")
        else:
            try:
                status = check_auth_status(claude_code_path.strip())
                if status.get("loggedIn"):
                    st.success(
                        f"Logged in as {status.get('email', 'unknown')} "
                        f"(subscription: {status.get('subscriptionType', 'unknown')})"
                    )
                else:
                    st.error("Not logged in. Run `claude auth login` in a terminal first.")
            except ClaudeAnalysisError as exc:
                st.error(str(exc))

    model_label = st.selectbox("Model", list(AVAILABLE_MODELS.keys()), index=list(AVAILABLE_MODELS.keys()).index(DEFAULT_MODEL_LABEL))
    model_id = AVAILABLE_MODELS[model_label]

    effort = st.selectbox("Effort (thoroughness vs. speed/cost)", EFFORT_LEVELS, index=EFFORT_LEVELS.index(DEFAULT_EFFORT))

    recursive = st.checkbox("Include subfolders", value=False)

    with st.expander("Advanced: system prompt"):
        system_prompt = st.text_area("System prompt", value=DEFAULT_SYSTEM_PROMPT, height=160)

    st.divider()
    if st.button("Clear results", use_container_width=True):
        reset_results()
        st.rerun()

st.title("🧪 Chemistry Document Analyzer")
st.caption("Analyze a folder of chemistry PDFs and Word documents with Claude, then export the results.")

# --- Step 1: folder selection ---
st.subheader("1. Select a folder")
folder_text = st.text_input(
    "Folder path containing PDF / Word documents",
    placeholder=r"C:\Users\you\Documents\chemistry_papers",
)

scan_col, _ = st.columns([1, 4])
with scan_col:
    scan_clicked = st.button("🔍 Scan folder", type="secondary")

if scan_clicked:
    reset_results()
    if not folder_text.strip():
        st.warning("Enter a folder path first.")
    else:
        folder_path = Path(folder_text.strip())
        try:
            with st.spinner("Scanning folder and reading documents..."):
                discovery = process_folder(folder_path, recursive=recursive)
            st.session_state.discovery = discovery
            logger.info("Scanned folder %s: %d document(s)", folder_path, len(discovery.documents))
        except (FileNotFoundError, NotADirectoryError) as exc:
            st.session_state.discovery = None
            st.error(str(exc))
        except Exception as exc:  # noqa: BLE001
            st.session_state.discovery = None
            logger.exception("Unexpected error scanning folder")
            st.error(f"Unexpected error scanning folder: {exc}")

discovery = st.session_state.discovery

if discovery is not None:
    readable = [d for d in discovery.documents if d.error is None]
    unreadable = [d for d in discovery.documents if d.error is not None]
    oversized = [d for d in readable if d.oversized]

    st.success(f"Found {len(discovery.documents)} file(s) in {discovery.folder} — {len(readable)} readable, {len(unreadable)} failed to read.")

    with st.expander(f"📄 File details ({len(discovery.documents)})", expanded=bool(unreadable)):
        for doc in discovery.documents:
            if doc.error:
                st.markdown(f"- ❌ **{doc.filename}** — {doc.error}")
            elif doc.oversized:
                st.markdown(f"- ⚠️ **{doc.filename}** — {doc.char_count:,} characters (very large; analysis may be slow/costly)")
            else:
                st.markdown(f"- ✅ **{doc.filename}** — {doc.char_count:,} characters")

    if oversized:
        st.info(f"{len(oversized)} document(s) are unusually large. They will still be sent in full — no content is truncated — but expect higher cost and latency.")

# --- Step 2: prompt ---
st.subheader("2. Describe the analysis you want")
user_prompt = st.text_area(
    "Analysis prompt",
    value=st.session_state.last_prompt,
    height=140,
    placeholder=(
        "Example: Identify every chemical compound mentioned, list any reported "
        "hazards or safety precautions, and summarize the key experimental findings."
    ),
)

# --- Step 3: run analysis ---
st.subheader("3. Run analysis")

can_run = discovery is not None and any(d.error is None for d in discovery.documents) and user_prompt.strip()
run_clicked = st.button("▶️ Run analysis", type="primary", disabled=not can_run)

if not can_run and discovery is not None:
    st.caption("Scan a folder with at least one readable document and enter a prompt to enable this button.")

if run_clicked:
    st.session_state.last_prompt = user_prompt
    analyzer = None

    resolved_path = (claude_code_path or "").strip()
    if not resolved_path:
        st.error("Enter the path to the `claude` executable in the sidebar first.")
    else:
        try:
            analyzer = ClaudeAnalyzer(
                executable_path=resolved_path,
                model=model_id,
                effort=effort,
                system_prompt=system_prompt,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("Failed to initialize Claude Code client")
            st.error(f"Could not initialize Claude Code client: {exc}")

    if analyzer is not None:
        rows: list[ReportRow] = []
        documents = discovery.documents
        progress_bar = st.progress(0.0)
        status_text = st.empty()

        for i, doc in enumerate(documents, start=1):
            status_text.text(f"Processing {i}/{len(documents)}: {doc.filename}")

            if doc.error is not None:
                rows.append(ReportRow(filename=doc.filename, status="Read Error", error=doc.error))
            else:
                try:
                    result = analyzer.analyze_document(doc.text, user_prompt, doc.filename)
                    rows.append(
                        ReportRow(
                            filename=doc.filename,
                            status="Success",
                            analysis=result.analysis,
                            char_count=doc.char_count,
                            input_tokens=result.input_tokens,
                            output_tokens=result.output_tokens,
                            cost_usd=result.cost_usd,
                        )
                    )
                except ClaudeAnalysisError as exc:
                    logger.error("Analysis failed for %s: %s", doc.filename, exc)
                    rows.append(
                        ReportRow(
                            filename=doc.filename,
                            status="Analysis Error",
                            error=str(exc),
                            char_count=doc.char_count,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Unexpected error analyzing %s", doc.filename)
                    rows.append(
                        ReportRow(
                            filename=doc.filename,
                            status="Analysis Error",
                            error=f"Unexpected error: {exc}",
                            char_count=doc.char_count,
                        )
                    )

            progress_bar.progress(i / len(documents))

        status_text.text(f"Done — processed {len(documents)} document(s).")
        st.session_state.results = rows

# --- Step 4: results & export ---
results = st.session_state.results
if results:
    st.subheader("4. Results")

    success_count = sum(1 for r in results if r.status == "Success")
    m1, m2, m3 = st.columns(3)
    m1.metric("Documents", len(results))
    m2.metric("Succeeded", success_count)
    m3.metric("Failed", len(results) - success_count)

    for row in results:
        icon = "✅" if row.status == "Success" else "❌"
        with st.expander(f"{icon} {row.filename} — {row.status}"):
            if row.status == "Success":
                st.markdown(row.analysis)
                caption = f"Input tokens: {row.input_tokens} · Output tokens: {row.output_tokens}"
                if row.cost_usd is not None:
                    caption += f" · Est. cost: ${row.cost_usd:.4f}"
                st.caption(caption)
            else:
                st.error(row.error)

    st.subheader("5. Export")
    excel_buffer = build_excel_report(results, st.session_state.last_prompt)
    word_buffer = build_word_report(results, st.session_state.last_prompt)

    dl1, dl2 = st.columns(2)
    with dl1:
        st.download_button(
            "⬇️ Download Excel report",
            data=excel_buffer,
            file_name="chemistry_analysis_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )
    with dl2:
        st.download_button(
            "⬇️ Download Word report",
            data=word_buffer,
            file_name="chemistry_analysis_report.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            use_container_width=True,
        )
