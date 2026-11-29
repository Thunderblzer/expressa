"""EXPRESA API: privacy-conscious communication support backend.

Run with: uvicorn backend.main:app --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import os
import re
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import translation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(ROOT, ".env"))

app = FastAPI(
    title="EXPRESA API",
    description="Backend services for accessible multilingual communication.",
    version="1.0.0",
)

origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",") if x.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

Language = Literal["en", "te", "hi"]

class TranslateRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    source_language: Language
    target_language: Language

class SuggestRequest(BaseModel):
    text: str = Field(default="", max_length=2000)
    context: Literal["Classroom", "Public help", "Everyday life", "Healthcare", "Transport"] = "Everyday life"
    language: Language = "en"

class TranslationResponse(BaseModel):
    translated_text: str
    source_language: str
    target_language: str
    provider: str


@app.get("/api/health")
async def health():
    providers = translation.configured_providers()
    return {
        "status": "ok",
        "service": "EXPRESA API",
        "translation_configured": bool(providers),
        "translation_provider": providers[0] if providers else None,
        "translation_providers": providers,
        "supported_languages": list(translation.SUPPORTED),
    }


@app.post("/api/translate", response_model=TranslationResponse)
async def translate(request: TranslateRequest):
    text = request.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="Please enter a message to translate.")
    if request.source_language == request.target_language:
        return TranslationResponse(
            translated_text=text,
            source_language=request.source_language,
            target_language=request.target_language,
            provider="same-language",
        )
    try:
        result = await translation.translate(text, request.source_language, request.target_language)
    except translation.ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return TranslationResponse(
        translated_text=result.text,
        source_language=request.source_language,
        target_language=request.target_language,
        provider=result.provider,
    )


SUGGESTIONS = {
    "urgent": ["Please help me.", "I need assistance now.", "Please call someone I trust."],
    "classroom": ["Please repeat that.", "I need a little more time.", "Could you explain it another way?"],
    "healthcare": ["I need medical help.", "I am not feeling well.", "Please explain the next step."],
    "transport": ["Where is this bus or train going?", "Please help me find my stop.", "I need directions."],
    "everyday": ["Please give me a moment.", "I would like to clarify.", "Thank you for listening."],
}

@app.post("/api/suggestions")
async def suggestions(request: SuggestRequest):
    """Return optional, deterministic suggestions. Nothing is spoken automatically."""
    combined = f"{request.text} {request.context}".lower()
    if re.search(r"\b(help|pain|hurt|emergency|danger|lost|urgent)\b", combined):
        category = "urgent"
    elif request.context == "Classroom" or re.search(r"\b(class|teacher|repeat|explain|lesson)\b", combined):
        category = "classroom"
    elif request.context == "Healthcare":
        category = "healthcare"
    elif request.context == "Transport":
        category = "transport"
    else:
        category = "everyday"
    # Suggestions are currently English templates; avoid falsely claiming translations.
    return {"suggestions": SUGGESTIONS[category], "language": "en", "category": category}


@app.get("/")
async def frontend():
    return FileResponse(os.path.join(ROOT, "index.html"))


app.mount("/static", StaticFiles(directory=os.path.join(ROOT, "static")), name="static")
