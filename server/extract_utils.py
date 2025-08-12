from __future__ import annotations
from typing import Dict, Any, Tuple
import json
import re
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
    for key, val in values.items():
        safe = html.escape(str(val)) if val is not None else ""
        text = text.replace(f"{{{{{key}}}}}", safe)
        text = text.replace(f"${{{key}}}", safe)
        text = text.replace(f"[{key}]", safe)
    return text


def build_filled_table_html(schema: SchemaModel, values: Dict[str, Any]) -> str:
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
        for row in table.rows:
            parts.append("<tr>")
            for cell in row.cells:
                # Prefer bound field value if present; else fall back to placeholder replacement
                rendered: str
                bound_key = getattr(cell, "field", None)
                if bound_key:
                    val = values.get(bound_key)
                    if isinstance(val, (dict, list)):
                        rendered = html.escape(json.dumps(val, ensure_ascii=False))
                    elif val is not None:
                        rendered = html.escape(str(val))
                    else:
                        rendered = _replace_placeholders(cell.text, values)
                else:
                    rendered = _replace_placeholders(cell.text, values)
                parts.append(
                    f"<td colspan=\"{cell.col_span}\" rowspan=\"{cell.row_span}\">{rendered}</td>"
                )
            parts.append("</tr>")
        parts.append("</table>")
    return "".join(parts)


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", (text or "").strip().lower()).strip("_")


def _tokenize_slug(slug: str) -> set:
    return set([t for t in slug.split("_") if t])


def _best_slug_match(candidate_slug: str, target_slugs: Dict[str, str]) -> Tuple[str | None, float]:
    """Return (original_key, score) best match for candidate_slug among target_slugs.
    Score is Jaccard over underscore tokens. Exact match returns score=1.0.
    """
    if candidate_slug in target_slugs:
        return target_slugs[candidate_slug], 1.0
    c_tokens = _tokenize_slug(candidate_slug)
    best_key = None
    best_score = 0.0
    for slug, original in target_slugs.items():
        t_tokens = _tokenize_slug(slug)
        if not c_tokens or not t_tokens:
            continue
        inter = len(c_tokens & t_tokens)
        union = len(c_tokens | t_tokens)
        score = inter / union if union else 0.0
        if score > best_score:
            best_score = score
            best_key = original
    return best_key, best_score


def extract_field_map_from_docx(file_content: bytes, target_fields: list[str]) -> Dict[str, Any]:
    """Parse DOCX tables and map cell values to field keys based on label/header.

    Heuristics:
    - First 1-2 rows are headers; first column is row label
    - Create multiple header key variants per column to improve matching:
      top__sub, sub-only, top-only
    - A candidate field key is label__headerVariant; if it appears in target_fields, capture the cell text
    """
    f = io.BytesIO(file_content)
    doc = Document(f)

    # Build slug index so we can match flexibly but assign to original keys
    slug_to_original: Dict[str, str] = {_slug(tf): tf for tf in target_fields}

    out: Dict[str, Any] = {}

    for t in doc.tables:
        raw_rows = [[(c.text or "").strip() for c in r.cells] for r in t.rows]
        if not raw_rows:
            continue
        num_cols = max(len(r) for r in raw_rows)

        # determine header rows (1 or 2)
        header_rows = 1
        if len(raw_rows) > 1:
            ratio = sum(1 for x in raw_rows[1] if x) / max(1, len(raw_rows[1]))
            if ratio >= 0.5:
                header_rows = 2

        # label column index (assume first)
        label_col = 0

        # build header variants per column
        top = raw_rows[0] if len(raw_rows) >= 1 else []
        sub = raw_rows[1] if header_rows == 2 and len(raw_rows) >= 2 else []

        header_variants: list[list[str]] = []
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

        # iterate data rows
        start_row = header_rows
        for ri in range(start_row, len(raw_rows)):
            row = raw_rows[ri]
            label = _slug(row[label_col]) if label_col < len(row) else f"row_{ri}"
            for ci in range(num_cols):
                if ci == label_col:
                    continue
                val = row[ci] if ci < len(row) else ""
                if not val or val.upper() == "N/A":
                    continue
                matched = False
                for hv in header_variants[ci]:
                    candidate = f"{label}__{hv}" if hv else label
                    cslug = _slug(candidate)
                    original_key, score = _best_slug_match(cslug, slug_to_original)
                    if original_key and score >= 0.6:
                        out[original_key] = val
                        matched = True
                        break
                if not matched:
                    # Try with raw cell header as final fallback
                    candidate = f"{label}__col_{ci}"
                    cslug = _slug(candidate)
                    original_key, score = _best_slug_match(cslug, slug_to_original)
                    if original_key and score >= 0.6:
                        out[original_key] = val

    return out


