import os
import json
import random
import requests
from typing import List, Dict, Any

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
GEMINI_API_URL = os.getenv(
    "GEMINI_API_URL",
    "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent",
)

MOCK = not GEMINI_API_KEY


def _mock_extract(fields: List[str], text: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for f in fields:
        out[f] = f"mock_{f}_value_{random.randint(1,99)}"
    return out


def extract_variables_with_gemini(fields: List[str], text: str) -> Dict[str, Any]:
    if MOCK:
        return _mock_extract(fields, text)

    prompt = f"""
You are an expert information extractor.
Return ONLY valid JSON mapping each field to its value (or null if missing).
Fields: {fields}

Text:
{text[:12000]}
"""

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "topK": 1,
            "topP": 1,
            "maxOutputTokens": 2048,
        },
    }

    url = f"{GEMINI_API_URL}?key={GEMINI_API_KEY}"
    headers = {"Content-Type": "application/json"}

    r = requests.post(url, json=payload, headers=headers, timeout=45)
    r.raise_for_status()
    data = r.json()

    try:
        text_out = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        if text_out.startswith("```json"):
            text_out = text_out[7:]
        if text_out.startswith("```"):
            text_out = text_out[3:]
        if text_out.endswith("```"):
            text_out = text_out[:-3]
        return json.loads(text_out)
    except Exception:
        # fallback safe empty mapping
        return {f: None for f in fields}