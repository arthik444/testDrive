import os
import io
import json
import uuid
from pathlib import Path
from typing import List, Optional, Dict, Any

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from dotenv import load_dotenv
import aiofiles

from .schema_parser import parse_docx_schema, SchemaModel
from .extract_utils import extract_text_from_pdf, extract_text_from_docx, build_filled_table_html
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


class ExtractTableResponse(BaseModel):
    filled_table_html: str
    extracted_values: Dict[str, Any]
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

    # Extract values for schema fields via Gemini (or mock)
    values = extract_variables_with_gemini(schema.fields, text)

    # Build filled table HTML
    html = build_filled_table_html(schema, values)

    return ExtractTableResponse(
        filled_table_html=html,
        extracted_values=values,
        doc=doc_name,
    )