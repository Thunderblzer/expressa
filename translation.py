"""Translation providers for EXPRESA.

Providers are tried in the order given by TRANSLATION_PROVIDERS (default:
"bhashini,libretranslate,mymemory"). A provider is skipped when it is not
configured, and the next one is used when a provider fails. MyMemory needs
no API key, so translation works out of the box.
"""
from __future__ import annotations

import os
import re
import time
from collections import OrderedDict
from dataclasses import dataclass

import httpx

SUPPORTED = ("en", "te", "hi")

# MyMemory rejects queries longer than 500 BYTES. Telugu/Hindi characters take
# 3 bytes each in UTF-8, so we must chunk by bytes, not by characters.
MYMEMORY_MAX_BYTES = 450
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?।॥])\s+|\n+")


class ProviderError(Exception):
    """A provider failed; the caller may try the next provider."""


@dataclass
class Result:
    text: str
    provider: str


# ---------------------------------------------------------------- helpers
def _timeout() -> float:
    try:
        return float(os.getenv("PROVIDER_TIMEOUT_SECONDS", "25"))
    except ValueError:
        return 25.0


def chunk_text(text: str, max_bytes: int = MYMEMORY_MAX_BYTES) -> list[str]:
    """Split text into pieces of at most max_bytes (UTF-8), preferring
    sentence boundaries, then word boundaries."""
    text = text.strip()
    if not text:
        return []
    pieces: list[str] = []
    current = ""
    for sentence in (s.strip() for s in _SENTENCE_SPLIT.split(text)):
        if not sentence:
            continue
        candidate = f"{current} {sentence}".strip()
        if len(candidate.encode("utf-8")) <= max_bytes:
            current = candidate
            continue
        if current:
            pieces.append(current)
            current = ""
        if len(sentence.encode("utf-8")) <= max_bytes:
            current = sentence
            continue
        # A single very long sentence: split on words, then on characters.
        for word in sentence.split():
            while len(word.encode("utf-8")) > max_bytes:
                cut = len(word)
                while len(word[:cut].encode("utf-8")) > max_bytes:
                    cut -= 1
                pieces.append(word[:cut])
                word = word[cut:]
            candidate = f"{current} {word}".strip()
            if len(candidate.encode("utf-8")) <= max_bytes:
                current = candidate
            else:
                pieces.append(current)
                current = word
    if current:
        pieces.append(current)
    return pieces


class _LRU:
    """Tiny in-memory cache so repeated phrases (AAC use) are instant and do
    not burn provider quota. Nothing is written to disk."""

    def __init__(self, size: int = 256, ttl: int = 3600):
        self.size, self.ttl = size, ttl
        self._d: OrderedDict[tuple, tuple[float, Result]] = OrderedDict()

    def get(self, key):
        item = self._d.get(key)
        if not item:
            return None
        if time.time() - item[0] > self.ttl:
            self._d.pop(key, None)
            return None
        self._d.move_to_end(key)
        return item[1]

    def set(self, key, value: Result):
        self._d[key] = (time.time(), value)
        self._d.move_to_end(key)
        while len(self._d) > self.size:
            self._d.popitem(last=False)


cache = _LRU()


# -------------------------------------------------------------- providers
def bhashini_configured() -> bool:
    return bool(os.getenv("BHASHINI_API_KEY") and os.getenv("BHASHINI_SERVICE_ID"))


def libretranslate_configured() -> bool:
    return bool(os.getenv("LIBRETRANSLATE_URL"))


async def _bhashini(client: httpx.AsyncClient, text: str, source: str, target: str) -> str:
    endpoint = os.getenv(
        "BHASHINI_ENDPOINT",
        "https://dhruva-api.bhashini.gov.in/services/inference/pipeline",
    )
    payload = {
        "pipelineTasks": [{
            "taskType": "translation",
            "config": {
                "language": {"sourceLanguage": source, "targetLanguage": target},
                "serviceId": os.getenv("BHASHINI_SERVICE_ID", ""),
            },
        }],
        "inputData": {"input": [{"source": text}]},
    }
    headers = {
        "Authorization": os.getenv("BHASHINI_API_KEY", ""),
        "Content-Type": "application/json",
    }
    if os.getenv("BHASHINI_USER_ID"):
        headers["userID"] = os.getenv("BHASHINI_USER_ID", "")
    r = await client.post(endpoint, json=payload, headers=headers)
    r.raise_for_status()
    try:
        out = r.json()["pipelineResponse"][0]["output"][0]["target"]
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ProviderError("BHASHINI returned an unexpected response format") from exc
    if not isinstance(out, str) or not out.strip():
        raise ProviderError("BHASHINI returned an empty translation")
    return out.strip()


async def _libretranslate(client: httpx.AsyncClient, text: str, source: str, target: str) -> str:
    url = os.getenv("LIBRETRANSLATE_URL", "").rstrip("/") + "/translate"
    body = {"q": text, "source": source, "target": target, "format": "text"}
    if os.getenv("LIBRETRANSLATE_API_KEY"):
        body["api_key"] = os.getenv("LIBRETRANSLATE_API_KEY")
    r = await client.post(url, json=body)
    r.raise_for_status()
    try:
        out = r.json()["translatedText"]
    except (KeyError, TypeError, ValueError) as exc:
        raise ProviderError("LibreTranslate returned an unexpected response format") from exc
    if not isinstance(out, str) or not out.strip():
        raise ProviderError("LibreTranslate returned an empty translation")
    return out.strip()


async def _mymemory(client: httpx.AsyncClient, text: str, source: str, target: str) -> str:
    url = os.getenv("MYMEMORY_URL", "https://api.mymemory.translated.net/get")
    parts: list[str] = []
    for piece in chunk_text(text):
        params = {"q": piece, "langpair": f"{source}|{target}"}
        if os.getenv("MYMEMORY_EMAIL"):  # raises free daily quota
            params["de"] = os.getenv("MYMEMORY_EMAIL")
        r = await client.get(url, params=params)
        r.raise_for_status()
        try:
            data = r.json()
            status = int(data.get("responseStatus", 200))
            out = data["responseData"]["translatedText"]
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ProviderError("MyMemory returned an unexpected response format") from exc
        if status != 200:
            raise ProviderError(f"MyMemory returned status {status}")
        if not isinstance(out, str) or not out.strip():
            raise ProviderError("MyMemory returned an empty translation")
        if "MYMEMORY WARNING" in out.upper():
            raise ProviderError("MyMemory free daily quota reached")
        parts.append(out.strip())
    if not parts:
        raise ProviderError("Nothing to translate")
    return " ".join(parts)


_PROVIDERS = {
    "bhashini": (bhashini_configured, _bhashini, "BHASHINI"),
    "libretranslate": (libretranslate_configured, _libretranslate, "LibreTranslate"),
    "mymemory": (lambda: True, _mymemory, "MyMemory"),
}


def provider_order() -> list[str]:
    raw = os.getenv("TRANSLATION_PROVIDERS", "bhashini,libretranslate,mymemory")
    names = [p.strip().lower() for p in raw.split(",") if p.strip()]
    return [n for n in names if n in _PROVIDERS]


def configured_providers() -> list[str]:
    return [_PROVIDERS[n][2] for n in provider_order() if _PROVIDERS[n][0]()]


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.TimeoutException):
        return "timed out"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    if isinstance(exc, ProviderError):
        return str(exc)
    return "could not be reached"


async def translate(text: str, source: str, target: str) -> Result:
    """Translate text, trying each configured provider in order.

    Raises ProviderError with a user-safe message if every provider fails.
    """
    key = (text, source, target)
    hit = cache.get(key)
    if hit:
        return hit

    failures: list[str] = []
    async with httpx.AsyncClient(timeout=_timeout(), follow_redirects=True) as client:
        for name in provider_order():
            is_configured, fn, label = _PROVIDERS[name]
            if not is_configured():
                continue
            try:
                out = await fn(client, text, source, target)
            except (httpx.HTTPError, ProviderError) as exc:
                failures.append(f"{label} {_describe(exc)}")
                continue
            result = Result(out, label)
            cache.set(key, result)
            return result
    if not failures:
        raise ProviderError("No translation provider is enabled. Check TRANSLATION_PROVIDERS in .env.")
    raise ProviderError("Translation failed (" + "; ".join(failures) + "). Please try again.")
