from __future__ import annotations
from typing import List, Optional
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
    # When schema has no explicit placeholders, bind data cells to a field key
    field: Optional[str] = None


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
    doc = Document(str(path))
    tables: List[TableModel] = []
    found_fields: List[str] = []

    for t in doc.tables:
        rows: List[RowModel] = []
        for r in t.rows:
            cells: List[CellModel] = []
            for c in r.cells:
                text = c.text.strip()
                cell = CellModel(text=text, col_span=1, row_span=1)
                cells.append(cell)
                found_fields += _extract_placeholders(text)
            rows.append(RowModel(cells=cells))
        tables.append(TableModel(rows=rows))

    def _slug(text: str) -> str:
        return re.sub(r"[^A-Za-z0-9_]+", "_", (text or "").strip().lower()).strip("_")

    # If no placeholders found, infer fields by combining row labels with column headers
    if not found_fields:
        inferred_fields: List[str] = []
        for table in tables:
            if not table.rows:
                continue
            # Heuristic: first 1-2 rows are headers; first column is label
            raw_rows = [[c.text for c in row.cells] for row in table.rows]
            num_cols = max((len(r) for r in raw_rows), default=0)
            header_rows = 1
            if len(raw_rows) > 1:
                ratio = sum(1 for x in raw_rows[1] if x) / max(1, len(raw_rows[1]))
                if ratio >= 0.5:
                    header_rows = 2

            label_col = 0
            top = raw_rows[0] if len(raw_rows) >= 1 else []
            sub = raw_rows[1] if header_rows == 2 and len(raw_rows) >= 2 else []

            header_variants: List[List[str]] = []
            for ci in range(num_cols):
                if ci == label_col:
                    header_variants.append([""])
                    continue
                top_slug = _slug(top[ci]) if ci < len(top) else ""
                sub_slug = _slug(sub[ci]) if ci < len(sub) else ""
                variants = []
                if top_slug and sub_slug:
                    variants.append(f"{top_slug}__{sub_slug}")
                if sub_slug:
                    variants.append(sub_slug)
                if top_slug:
                    variants.append(top_slug)
                if not variants:
                    variants.append(f"col_{ci}")
                header_variants.append(variants)

            # Bind data cells to inferred fields and collect field names
            for ri in range(header_rows, len(table.rows)):
                row = table.rows[ri]
                row_label = _slug(row.cells[label_col].text) if row.cells else f"row_{ri}"
                for ci in range(num_cols):
                    if ci == label_col or ci >= len(row.cells):
                        continue
                    hv = header_variants[ci][0] if header_variants and ci < len(header_variants) else ""
                    field_key = f"{row_label}__{hv}" if hv else row_label
                    # attach to the cell
                    row.cells[ci].field = field_key
                    inferred_fields.append(field_key)

        found_fields = list(dict.fromkeys(inferred_fields))

    return SchemaModel(fields=found_fields, tables=tables)


