import json
import uuid
from pathlib import Path
from typing import List, Dict, Any

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import aiofiles

from .schema_parser import parse_docx_schema, SchemaModel
from .extract_utils import (
    extract_text_from_pdf,
    extract_text_from_docx,
    build_filled_table_html,
    extract_field_map_from_docx,
)
from .gemini_client import extract_variables_with_gemini


ROOT = Path(__file__).resolve().parent.parent
UPLOAD_DIR = ROOT / "uploads"
SCHEMA_DIR = UPLOAD_DIR / "schemas"
DOCS_DIR = UPLOAD_DIR / "docs"
for d in [UPLOAD_DIR, SCHEMA_DIR, DOCS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="TestDrive Table Extraction Prototype", version="0.1.0")

# CORS (dev-friendly)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static serving (uploads)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class UploadSchemaResponse(BaseModel):
    schema_id: str
    filename: str
    fields: List[str]
    tables: Any
    preview_html: str


class ExtractTableRequest(BaseModel):
    schema_id: str
    docs: List[str]


class ExtractTableResponse(BaseModel):
    filled_table_html: str
    doc: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/upload-schema", response_model=UploadSchemaResponse)
async def upload_schema(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Schema must be a .docx file")

    # Save schema file
    schema_id = f"{uuid.uuid4().hex}.docx"
    schema_path = SCHEMA_DIR / schema_id
    content = await file.read()
    async with aiofiles.open(schema_path, "wb") as f:
        await f.write(content)

    # Parse
    try:
        schema: SchemaModel = parse_docx_schema(schema_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse schema: {e}")

    # Persist parsed schema JSON alongside file
    schema_json_path = schema_path.with_suffix(".json")
    async with aiofiles.open(schema_json_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(schema.dict(), ensure_ascii=False))

    preview_html = build_filled_table_html(schema, {})

    return UploadSchemaResponse(
        schema_id=schema_id,
        filename=file.filename,
        fields=schema.fields,
        tables=schema.tables,
        preview_html=preview_html,
    )


@app.post("/upload-doc")
async def upload_doc(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file name")

    target = DOCS_DIR / file.filename
    content = await file.read()
    async with aiofiles.open(target, "wb") as f:
        await f.write(content)

    return {"filename": file.filename, "url": f"/uploads/docs/{file.filename}"}


def _read_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in [".txt", ".md", ".csv"]:
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".pdf":
        return extract_text_from_pdf(path.read_bytes())
    if suffix in [".docx", ".doc"]:
        return extract_text_from_docx(path.read_bytes())
    # Fallback
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


@app.post("/extract-table", response_model=ExtractTableResponse)
async def extract_table(req: ExtractTableRequest):
    schema_path = SCHEMA_DIR / req.schema_id
    if not schema_path.exists():
        raise HTTPException(status_code=404, detail="Schema not found")

    schema_json_path = schema_path.with_suffix(".json")
    if not schema_json_path.exists():
        raise HTTPException(status_code=500, detail="Schema JSON missing")

    schema_data = json.loads(schema_json_path.read_text(encoding="utf-8"))
    schema = SchemaModel(**schema_data)

    if not req.docs:
        raise HTTPException(status_code=400, detail="No documents provided")

    # MVP: use first document
    doc_name = req.docs[0]
    doc_path = DOCS_DIR / doc_name
    if not doc_path.exists():
        raise HTTPException(status_code=404, detail=f"Doc not found: {doc_name}")

    # Prefer structural extraction for DOCX
    values: Dict[str, Any] = {}
    if doc_path.suffix.lower() in [".docx", ".doc"]:
        # Try structural extraction first (label x header). Keys are normalized back to original names.
        values = extract_field_map_from_docx(doc_path.read_bytes(), schema.fields)
        # Fallback: full text extraction to fill remaining missing fields
        text = _read_document_text(doc_path)
        remaining = [f for f in schema.fields if f not in values or values[f] in (None, "", [])]
        if remaining:
            filled = extract_variables_with_gemini(remaining, text)
            for k, v in (filled or {}).items():
                if k not in values or values[k] in (None, "", []):
                    values[k] = v
    else:
        text = _read_document_text(doc_path)
        values = extract_variables_with_gemini(schema.fields, text)

    # Build filled table HTML
    html = build_filled_table_html(schema, values)

    return ExtractTableResponse(
        filled_table_html=html,
        doc=doc_name,
    )

import json
import uuid
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import aiofiles

from .schema_parser import parse_docx_schema, SchemaModel
from .extract_utils import (
    extract_text_from_pdf,
    extract_text_from_docx,
    build_filled_table_html,
    extract_field_map_from_docx,
)
from .gemini_client import extract_variables_with_gemini

# Load env
load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
UPLOAD_DIR = ROOT / "uploads"
SCHEMA_DIR = UPLOAD_DIR / "schemas"
DOCS_DIR = UPLOAD_DIR / "docs"
for d in [UPLOAD_DIR, SCHEMA_DIR, DOCS_DIR]:
    d.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="TestDrive Table Extraction Prototype", version="0.1.0")

# CORS (dev-friendly)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static serving (uploads)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(ROOT / "static")), name="static")


class UploadSchemaResponse(BaseModel):
    schema_id: str
    filename: str
    fields: List[str]
    tables: Any
    preview_html: str


class ExtractTableRequest(BaseModel):
    schema_id: str
    docs: List[str]
    # Optional: restrict extraction to specific fields
    fields: Optional[List[str]] = None
    # Optional: provide known values to pre-fill/override
    preseed: Optional[Dict[str, Any]] = None


class ExtractTableResponse(BaseModel):
    filled_table_html: str
    extracted_values: Dict[str, Any]
    missing_fields: List[str]
    doc: str


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/upload-schema", response_model=UploadSchemaResponse)
async def upload_schema(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(".docx"):
        raise HTTPException(status_code=400, detail="Schema must be a .docx file")

    # Save schema file
    schema_id = f"{uuid.uuid4().hex}.docx"
    schema_path = SCHEMA_DIR / schema_id
    content = await file.read()
    async with aiofiles.open(schema_path, "wb") as f:
        await f.write(content)

    # Parse
    try:
        schema: SchemaModel = parse_docx_schema(schema_path)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to parse schema: {e}")

    # Persist parsed schema JSON alongside file
    schema_json_path = schema_path.with_suffix(".json")
    async with aiofiles.open(schema_json_path, "w", encoding="utf-8") as f:
        await f.write(json.dumps(schema.dict(), ensure_ascii=False))

    preview_html = build_filled_table_html(schema, {})

    return UploadSchemaResponse(
        schema_id=schema_id,
        filename=file.filename,
        fields=schema.fields,
        tables=schema.tables,
        preview_html=preview_html,
    )


@app.post("/upload-doc")
async def upload_doc(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file name")

    target = DOCS_DIR / file.filename
    content = await file.read()
    async with aiofiles.open(target, "wb") as f:
        await f.write(content)

    return {"filename": file.filename, "url": f"/uploads/docs/{file.filename}"}


def _read_document_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in [".txt", ".md", ".csv"]:
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix == ".pdf":
        return extract_text_from_pdf(path.read_bytes())
    if suffix in [".docx", ".doc"]:
        return extract_text_from_docx(path.read_bytes())
    # Fallback
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


@app.post("/extract-table", response_model=ExtractTableResponse)
async def extract_table(req: ExtractTableRequest):
    schema_path = SCHEMA_DIR / req.schema_id
    if not schema_path.exists():
        raise HTTPException(status_code=404, detail="Schema not found")

    schema_json_path = schema_path.with_suffix(".json")
    if not schema_json_path.exists():
        raise HTTPException(status_code=500, detail="Schema JSON missing")

    schema_data = json.loads(schema_json_path.read_text(encoding="utf-8"))
    schema = SchemaModel(**schema_data)

    if not req.docs:
        raise HTTPException(status_code=400, detail="No documents provided")

    # MVP: use first document
    doc_name = req.docs[0]
    doc_path = DOCS_DIR / doc_name
    if not doc_path.exists():
        raise HTTPException(status_code=404, detail=f"Doc not found: {doc_name}")

    text = _read_document_text(doc_path)

    # Build a compact schema summary (headers + row labels) for better guidance
    def _schema_summary(s: SchemaModel) -> str:
        lines: List[str] = []
        for t in s.tables:
            # header guess: first row(s)
            if not t.rows:
                continue
            header = [c.text for c in t.rows[0].cells]
            lines.append("HEADERS: " + " | ".join(header))
            # collect first-column labels
            for ri, row in enumerate(t.rows[1:], start=1):
                if row.cells:
                    lines.append("LABEL: " + (row.cells[0].text or ""))
        return "\n".join(lines)

    schema_summary = _schema_summary(schema)

    # Determine target fields
    target_fields = req.fields if req.fields else schema.fields

    # Pass 0: direct table mapping for DOCX sources (structural extraction)
    values_struct: Dict[str, Any] = {}
    if doc_path.suffix.lower() == ".docx":
        values_struct = extract_field_map_from_docx(doc_path.read_bytes(), target_fields)

    # Pass 1: global extraction on full text (fills what structure couldn't)
    values_global = extract_variables_with_gemini(target_fields, text, schema_summary=schema_summary)

    # Helper to conservatively merge two dicts (keep existing non-empty values)
    def conservative_merge(base: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(base)
        for k, v in (updates or {}).items():
            if k not in out or out[k] in (None, "", []):
                out[k] = v
        return out

    # Build per-field context windows from the serialized text
    def build_field_contexts(s: SchemaModel, source_text: str) -> Dict[str, str]:
        lines = source_text.splitlines()
        ctx: Dict[str, str] = {}

        def slug_to_words(slug: str) -> List[str]:
            return [w for w in slug.replace("__", " ").replace("_", " ").split() if w]

        # Try to reconstruct field slugs from bound cells if available
        for t in s.tables:
            for row in t.rows:
                for cell in row.cells:
                    if getattr(cell, "field", None):
                        fkey = cell.field
                        tokens = slug_to_words(fkey)
                        # Find lines that contain most tokens
                        hits: List[str] = []
                        for i, ln in enumerate(lines):
                            score = sum(1 for tok in tokens if tok.lower() in ln.lower())
                            if score >= max(1, len(tokens) - 1):
                                window = lines[max(0, i - 2): i + 3]
                                hits.append("\n".join(window))
                        if hits and fkey not in ctx:
                            ctx[fkey] = ("\n---\n").join(hits)[:4000]
        return ctx

    field_contexts = build_field_contexts(schema, text)

    # Determine which fields are still missing
    def is_missing(val: Any) -> bool:
        return (val is None) or (val == "") or (val == [])

    missing_after_global = [f for f in target_fields if is_missing(values_global.get(f))]

    # Pass 2: targeted per-field extraction using small contexts
    values_targeted: Dict[str, Any] = {}
    for f in missing_after_global:
        ctx = field_contexts.get(f)
        if not ctx:
            continue
        resp = extract_variables_with_gemini([f], ctx, schema_summary=None)
        values_targeted.update(resp or {})

    # Merge results conservatively
    # Merge: structured > global > targeted (keep first non-empty)
    values = conservative_merge(values_struct, values_global)
    values = conservative_merge(values, values_targeted)

    # Merge preseed overrides if provided
    if req.preseed:
        values.update(req.preseed)

    # Track missing fields (null/empty) after both passes
    missing_fields = [
        f for f in target_fields
        if (f not in values) or (values[f] is None) or (values[f] == "") or (values[f] == [])
    ]

    # Build filled table HTML
    html = build_filled_table_html(schema, values)

    return ExtractTableResponse(
        filled_table_html=html,
        extracted_values=values,
        missing_fields=missing_fields,
        doc=doc_name,
    )


# --------- Samples ----------
def _slug(text: str) -> str:
    import re
    return re.sub(r"[^A-Za-z0-9_]+", "_", text.strip().lower()).strip("_")


def _generate_sample_schema_docx(path: Path) -> None:
    from docx import Document as Doc
    doc = Doc()
    table = doc.add_table(rows=10, cols=6)
    headers_top = ["", "Treatment", "Treatment", "Treatment", "Prognosis", "Prognosis"]
    headers_sub = ["", "Duration", "Dosage", "Timeline", "Outcome", "Follow-up"]
    labels = [
        "Surgical approach",
        "Chemotherapy",
        "Radiation Therapy",
        "Pharmacopuncture Therapies",
        "Palliative Care",
        "Oral Antibiotic Therapy",
        "Immunotherapy",
        "Ibrutinib Treatment",
    ]
    cols = ["duration", "dosage", "timeline", "outcome", "follow_up"]

    # Row 0
    for ci, txt in enumerate(headers_top):
        table.cell(0, ci).text = txt
    # Row 1
    for ci, txt in enumerate(headers_sub):
        table.cell(1, ci).text = txt
    # Rows with labels and placeholders
    for i, label in enumerate(labels, start=2):
        table.cell(i, 0).text = label
        label_slug = _slug(label)
        for j, col in enumerate(cols, start=1):
            table.cell(i, j).text = f"{{{{{label_slug}__{col}}}}}"

    doc.save(str(path))


def _generate_sample_extract_txt(path: Path) -> None:
    content = (
        "Patient underwent chemotherapy for 6 months with a dosage of 200mg every two weeks. "
        "Timeline started in Jan 2024 and ended in June 2024. Outcome showed partial remission. "
        "Follow-up scheduled quarterly. Surgical approach was laparoscopic with a 3-hour duration. "
        "Radiation therapy lasted 4 weeks. Immunotherapy administered at low dosage over a short timeline."
    )
    path.write_text(content, encoding="utf-8")


@app.get("/sample/schema-docx")
async def sample_schema_docx():
    sample_path = SCHEMA_DIR / "sample_schema.docx"
    if not sample_path.exists():
        _generate_sample_schema_docx(sample_path)
    return FileResponse(
        str(sample_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename="sample_schema.docx",
    )


@app.get("/sample/extract-doc")
async def sample_extract_doc():
    sample_doc = DOCS_DIR / "sample_case.txt"
    if not sample_doc.exists():
        _generate_sample_extract_txt(sample_doc)
    return FileResponse(
        str(sample_doc), media_type="text/plain", filename="sample_case.txt"
    )

