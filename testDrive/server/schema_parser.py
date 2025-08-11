from __future__ import annotations
from typing import List, Dict, Any, Optional
from pathlib import Path
from pydantic import BaseModel
from docx import Document

import re

PLACEHOLDER_PATTERNS = [
    re.compile(r"\{\{\s*([A-Za-z0-9_\-]+)\s*\}\}"),
    re.compile(r"\$\{\s*([A-Za-z0-9_\-]+)\s*\}"),
    re.compile(r"\[\s*([A-Za-z0-9_\-]+)\s*\]")
]


class CellModel(BaseModel):
    text: str
    col_span: int = 1
    row_span: int = 1


class RowModel(BaseModel):
    cells: List[CellModel]


class TableModel(BaseModel):
    rows: List[RowModel]


class SchemaModel(BaseModel):
    fields: List[str]
    tables: List[TableModel]


def _extract_placeholders(text: str) -> List[str]:
    fields: List[str] = []
    for pat in PLACEHOLDER_PATTERNS:
        fields += pat.findall(text)
    return list(dict.fromkeys(fields))


def parse_docx_schema(path: Path) -> SchemaModel:
    """Parse a DOCX file and extract table structure + placeholders as field names.
    Note: MVP ignores complex merged-cell geometry; spans are set to 1.
    """
    doc = Document(str(path))

    tables: List[TableModel] = []
    found_fields: List[str] = []

    for t in doc.tables:
        rows: List[RowModel] = []
        for r in t.rows:
            cells: List[CellModel] = []
            for c in r.cells:
                text = c.text.strip()
                cells.append(CellModel(text=text, col_span=1, row_span=1))
                found_fields += _extract_placeholders(text)
            rows.append(RowModel(cells=cells))
        tables.append(TableModel(rows=rows))

    # If no placeholders found, attempt a primitive heuristic: any cell
    # that looks like a label (ends with ':'), emit a field using slug.
    if not found_fields:
        label_fields: List[str] = []
        for table in tables:
            for row in table.rows:
                for cell in row.cells:
                    txt = cell.text
                    if txt.endswith(":") and len(txt) < 50:
                        slug = re.sub(r"[^A-Za-z0-9_]+", "_", txt[:-1].strip()).lower()
                        if slug:
                            label_fields.append(slug)
        found_fields = list(dict.fromkeys(label_fields))

    return SchemaModel(fields=found_fields, tables=tables)