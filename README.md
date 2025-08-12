# TestDrive Table Extraction Prototype

## Quick start

1. Create venv and install deps

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

2. Run backend

```bash
uvicorn server.main:app --host 0.0.0.0 --port 8010 --reload
```

3. Open frontend

- Open `static/index.html` in a browser, or
- Serve it locally and point it to `http://localhost:8010`

## Environment

Create `.env` in project root if you want real Gemini calls:

```
GEMINI_API_KEY=your_key
GEMINI_API_URL=https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent
```

If not set, a mock extractor returns placeholder values so you can test end-to-end.

## What it does

- Upload DOCX schema with a table; the server parses table cells and placeholders like `{{field}}` or `${field}`.
- Upload a document (txt/pdf/docx) to extract from.
- Extracts values for detected fields using Gemini (or mock) and renders a filled table HTML matching the schema.

# TestDrive Table Extraction Prototype

## Quick start

1. Create venv and install deps

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

2. Run backend

```bash
uvicorn server.main:app --host 0.0.0.0 --port 8010 --reload
```

3. Open frontend

- Open `static/index.html` in a browser, or
- Serve it locally and point it to `http://localhost:8010`

## Environment

Create `.env` in project root if you want real Gemini calls:

```
GEMINI_API_KEY=your_key
GEMINI_API_URL=https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent
```

If not set, a mock extractor returns placeholder values so you can test end-to-end.

## What it does

- Upload DOCX schema with a table; the server parses table cells and placeholders like `{{field}}` or `${field}`.
- Upload a document (txt/pdf/docx) to extract from.
- Extracts values for detected fields using Gemini (or mock) and renders a filled table HTML matching the schema.



