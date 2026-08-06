"""Builds Excel and Word reports from analysis results.

Both export functions return an in-memory BytesIO buffer rather than
writing to disk, so the Streamlit UI can hand them straight to
``st.download_button`` without managing temp files.
"""

from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from typing import List, Optional

from docx import Document as WordDocument
from docx.shared import Pt, RGBColor
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class ReportRow:
    """One row of report input - agnostic of whether it came from a
    successful analysis or a file/analysis failure."""

    filename: str
    status: str  # "Success", "Read Error", "Analysis Error"
    analysis: str = ""
    error: str = ""
    char_count: int = 0
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    cost_usd: Optional[float] = None


def build_excel_report(rows: List[ReportRow], user_prompt: str) -> BytesIO:
    """Build an .xlsx workbook summarizing all analysis results."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Analysis Results"

    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    wrap = Alignment(wrap_text=True, vertical="top")

    ws.append(["Chemistry Document Analysis Report"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Prompt: {user_prompt}"])
    ws.append([f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    ws.append([])

    headers = ["Filename", "Status", "Analysis", "Error", "Characters", "Input Tokens", "Output Tokens", "Cost (USD, est.)"]
    ws.append(headers)
    header_row_idx = ws.max_row
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font

    for row in rows:
        ws.append([
            row.filename,
            row.status,
            row.analysis,
            row.error,
            row.char_count,
            row.input_tokens or "",
            row.output_tokens or "",
            round(row.cost_usd, 4) if row.cost_usd is not None else "",
        ])
        current_row = ws.max_row
        ws.cell(row=current_row, column=3).alignment = wrap
        ws.cell(row=current_row, column=4).alignment = wrap

    column_widths = {"A": 30, "B": 14, "C": 90, "D": 40, "E": 12, "F": 12, "G": 12, "H": 16}
    for col_letter, width in column_widths.items():
        ws.column_dimensions[col_letter].width = width

    buffer = BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    logger.info("Built Excel report with %d rows", len(rows))
    return buffer


def build_word_report(rows: List[ReportRow], user_prompt: str) -> BytesIO:
    """Build a .docx report with one section per analyzed document."""
    doc = WordDocument()

    title = doc.add_heading("Chemistry Document Analysis Report", level=0)
    title.alignment = 1  # center

    meta = doc.add_paragraph()
    meta.add_run(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n").italic = True
    meta.add_run(f"Prompt used: {user_prompt}").italic = True

    doc.add_paragraph()
    summary = doc.add_paragraph()
    success_count = sum(1 for r in rows if r.status == "Success")
    summary.add_run(f"Documents processed: {len(rows)}  |  Succeeded: {success_count}  |  Failed: {len(rows) - success_count}").bold = True

    doc.add_page_break()

    for row in rows:
        doc.add_heading(row.filename, level=1)

        status_para = doc.add_paragraph()
        status_run = status_para.add_run(f"Status: {row.status}")
        status_run.bold = True
        if row.status != "Success":
            status_run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)

        if row.status == "Success":
            if row.input_tokens or row.output_tokens or row.cost_usd:
                meta_line = doc.add_paragraph()
                meta_parts = []
                if row.input_tokens is not None:
                    meta_parts.append(f"Input tokens: {row.input_tokens}")
                if row.output_tokens is not None:
                    meta_parts.append(f"Output tokens: {row.output_tokens}")
                if row.cost_usd is not None:
                    meta_parts.append(f"Est. cost: ${row.cost_usd:.4f}")
                meta_line.add_run(" | ".join(meta_parts)).italic = True

            for line in row.analysis.split("\n"):
                p = doc.add_paragraph(line)
                p.style.font.size = Pt(11)
        else:
            doc.add_paragraph(row.error or "Unknown error")

        doc.add_paragraph()  # spacing between sections

    buffer = BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    logger.info("Built Word report with %d sections", len(rows))
    return buffer
