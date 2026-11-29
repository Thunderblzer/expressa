# EXPRESA — web app + backend

EXPRESA is an accessible communication-assistance prototype with a browser frontend and a Python/FastAPI backend.

## Run with Docker (one command)

```bash
docker compose up --build
```

Then open http://localhost:8000. No `.env` file and no secret keys are needed: the app starts and translation works through the free MyMemory provider. To use optional keys (BHASHINI, LibreTranslate), copy `.env.example` to `.env` and fill them in.

## What is implemented

### Frontend
- Speak screen with explicit microphone start/stop and editable transcript (browser Web Speech API where supported).
- AAC communication board with essential vocabulary, categories, sentence builder, undo, clear, and layout freeze.
- Text-to-speech using voices installed in the browser; speaking always requires an explicit user action.
- Text entry, favourites, quick phrases, accessibility text sizing, and demo scenarios.
- Translation screen connected to the backend; it shows provider errors instead of fabricating a translation.

### Backend
- `GET /api/health` — service status and which translation providers are active.
- `POST /api/translate` — validates input and translates through a provider chain (BHASHINI → LibreTranslate → MyMemory) with automatic fallback.
- `POST /api/suggestions` — deterministic, context-aware English suggestions. Suggestions are optional and are never spoken automatically.
- Provider credentials are read from server-side environment variables; they are not sent to the browser.
- Request length limits, provider timeout handling, and non-sensitive error messages.
- FastAPI API documentation at `/docs` when the server is running.

## Run on Windows
1. Extract the ZIP.
2. Install Python 3.10 or newer.
3. Double-click `run_backend.bat` (or run it from Command Prompt).
4. It creates a virtual environment, installs requirements, creates `.env` from `.env.example` if needed, and starts the server.
5. Open **http://127.0.0.1:8000** in Chrome or Edge.

## Run on macOS / Linux
```bash
chmod +x run_backend.sh
./run_backend.sh
```
Then open http://127.0.0.1:8000.

Alternative manual setup:
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # Windows: copy .env.example .env
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

## Translation (works out of the box)

Translation no longer needs credentials. The backend tries providers in order (`TRANSLATION_PROVIDERS` in `.env`) and falls back automatically if one fails:

1. **BHASHINI** — used only if `BHASHINI_API_KEY` and `BHASHINI_SERVICE_ID` are set (best quality for Telugu/Hindi).
2. **LibreTranslate** — used only if `LIBRETRANSLATE_URL` points to your own server.
3. **MyMemory** — free, no key. Long text is split into safe chunks (Telugu/Hindi use 3 bytes per character, and MyMemory limits requests to 500 bytes). Set `MYMEMORY_EMAIL` for a higher free daily quota.

Repeated phrases are cached in memory (never on disk). Check which providers are active at `http://127.0.0.1:8000/api/health`. Machine translation can be wrong, so always review it before relying on it, especially for medical or emergency use.

Never paste API keys into `index.html`, screenshots, source control, or a public ZIP.

## API examples

Health:
```bash
curl http://127.0.0.1:8000/api/health
```

Translation:
```bash
curl -X POST http://127.0.0.1:8000/api/translate \\
  -H "Content-Type: application/json" \\
  -d '{"text":"I need help","source_language":"en","target_language":"te"}'
```

Suggestions:
```bash
curl -X POST http://127.0.0.1:8000/api/suggestions \\
  -H "Content-Type: application/json" \\
  -d '{"text":"Please repeat the question","context":"Classroom","language":"en"}'
```

## Important limitations before public/production deployment

- The default free translation provider has daily quota limits and variable quality; use BHASHINI or your own LibreTranslate server for heavier use.
- Speech recognition currently uses the browser's Web Speech API, not a server-hosted IndicConformer model. Browser support and language quality vary; some browsers process audio through their own cloud service.
- Speech playback uses voices installed on the user's device. A hosted neural TTS provider is not connected yet.
- Suggestions are deterministic English templates, not an LLM, and do not provide medical or emergency advice.
- No user accounts, cloud storage, analytics, or transcript database are included. The backend does not intentionally persist submitted text.
- Before public deployment, add HTTPS, a production CORS allowlist, rate limiting, abuse protection, monitoring, security review, and explicit privacy/consent disclosures. Do not treat this prototype as the sole channel for emergencies.

## Project structure

```text
expresa-web/
  index.html
  backend/
    __init__.py
    main.py
    translation.py
  static/
    styles.css
    app.js
  requirements.txt
  .env.example
  .gitignore
  run_backend.bat
  run_backend.sh
  README.md
```
