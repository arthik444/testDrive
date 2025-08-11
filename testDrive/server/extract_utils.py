from __future__ import annotations
from typing import Dict, Any
from pydantic import BaseModel
import html
import io
import PyPDF2
from docx import Document

from .schema_parser import SchemaModel


def extract_text_from_pdf(file_content: bytes) -> str:
    pdf_file = io.BytesIO(file_content)
    reader = PyPDF2.PdfReader(pdf_file)
    out = []
    for page in reader.pages:
        try:
            out.append(page.extract_text() or "")
        except Exception:
            pass
    return "\n".join(out)


def extract_text_from_docx(file_content: bytes) -> str:
    f = io.BytesIO(file_content)
    doc = Document(f)
    texts = [p.text for p in doc.paragraphs]
    return "\n".join(texts)


def _replace_placeholders(text: str, values: Dict[str, Any]) -> str:
    # Replace {{field}} and ${field} and [field]
    for key, val in values.items():
        safe = html.escape(str(val)) if val is not None else ""
        text = text.replace(f"{{{{{key}}}}}", safe)
        text = text.replace(f"${{{key}}}", safe)
        text = text.replace(f"[{key}]", safe)
    return text


def build_filled_table_html(schema: SchemaModel, values: Dict[str, Any]) -> str:
    # Inline minimal styles for readability
    styles = (
        "<style>"
        ".schema-table{border-collapse:collapse;width:100%;max-width:100%;}"
        ".schema-table td,.schema-table th{border:1px solid #e5e7eb;padding:8px;vertical-align:top;}"
        ".schema-table thead th{background:#f9fafb;font-weight:600;}"
        ".schema-label{color:#374151;font-weight:600;}"
        "</style>"
    )

    parts = [styles]
    for table in schema.tables:
        parts.append('<table class="schema-table">')
        for ri, row in enumerate(table.rows):
            parts.append("<tr>")
            for cell in row.cells:
                text = cell.text
                filled = _replace_placeholders(text, values)
                parts.append(
                    f"<td colspan=\"{cell.col_span}\" rowspan=\"{cell.row_span}\">{filled}</td>"
                )
            parts.append("</tr>")
        parts.append("</table>")
    return "".join(parts)