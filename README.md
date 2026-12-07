# GD AI Studio – ATS Resume Builder & Resume Analyzer

Live site: [https://cv-ai-resume-roan.vercel.app/](https://cv-ai-resume-roan.vercel.app/)  
Direct Resume Analyzer page: [https://cv-ai-resume-roan.vercel.app/analyzer](https://cv-ai-resume-roan.vercel.app/analyzer)

## Features

- **Resume Analyzer (Python / Flask + Gemini API)**:
  - Upload `.pdf` or `.docx` (max 5 MB) with optional job description.
  - Extracts text cleanly on the server and deletes temporary upload files immediately — resumes and results are never stored.
  - Returns a 0–100 score ring, max 3 strengths, max 3 weaknesses, missing keywords (only when a job description is provided), and top 3 fixes.
  - Handles `503` / `429` from Gemini with 3 automatic retries (`1s`, `2s`, `4s`), file-hash caching, and a per-IP limit of `5` analyses per hour.
- **ATS Resume Builder (FastAPI)**:
  - Step-by-step builder, `.docx` / `.pdf` import, factual AI tailoring, live ATS templates, and selectable PDF/DOCX export.

## Folder Structure

```text
cv-ai-resume/
├── api/
│   └── index.py                 # Vercel Python serverless entrypoint
├── backend/
│   ├── analyzer_flask.py        # Flask Resume Analyzer app (CORS, rate limit, cache, Gemini)
│   ├── app/
│   │   ├── main.py              # FastAPI app + Flask WSGI bridge for /api/analyze
│   │   ├── api/routes.py        # Builder endpoints (/parse, /improve, /tailor, /export-*)
│   │   ├── core/                # Config, rate limiting, cache, logging
│   │   ├── database/            # SQLite/PostgreSQL setup for builder cache
│   │   ├── schemas/             # Pydantic schemas
│   │   └── services/            # PDF/DOCX exporters, importer, AI coach, validators
│   ├── tests/                   # Pytest test suite
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/
│   ├── index.html               # Main app (Builder + Resume Analyzer tab)
│   ├── analyzer.html            # Standalone single-page Resume Analyzer (/analyzer)
│   ├── analyzer.js              # Reusable Resume Analyzer frontend controller
│   ├── app.js                   # Builder frontend controller
│   └── styles.css               # Responsive light/dark UI styles
├── .env.example
├── requirements.txt             # Root dependencies for Vercel
└── vercel.json                  # Rewrites & security headers
```

## Setup

1. Create a `.env` file from `.env.example`:

```bash
cp .env.example .env
```

2. Add your Gemini API key and model name in `.env`:

```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

3. Install Python dependencies:

```bash
pip install -r backend/requirements.txt
```

## Run Locally

### Option 1: Standalone Flask Resume Analyzer
Start the Flask backend on port `5000`:

```bash
python backend/analyzer_flask.py
```

Serve the frontend folder in another terminal:

```bash
cd frontend
python -m http.server 5500
```

Open [http://127.0.0.1:5500/analyzer.html](http://127.0.0.1:5500/analyzer.html).

### Option 2: Full App (Builder + Resume Analyzer)
Start the backend API on port `8016`:

```bash
cd backend
uvicorn app.main:app --reload --port 8016
```

Serve the frontend on port `5516`:

```bash
cd frontend
python -m http.server 5516
```

Open [http://127.0.0.1:5516](http://127.0.0.1:5516).

## Run Tests

```bash
cd backend
pytest
```

## Deploy to Vercel

1. Connect this repository in Vercel (or run `vercel --prod` from `cv-ai-resume/`).
2. In **Project Settings → Environment Variables**, set:
   - `GEMINI_API_KEY` (your server-side key)
   - `GEMINI_MODEL` (e.g. `gemini-2.5-flash`)
   - Optional builder vars (`OPENAI_API_KEY`, `PARSE_MODEL`, `IMPROVE_MODEL`, `DATABASE_URL`)
3. `vercel.json` serves `frontend/` statically and routes `/api/(.*)` to `api/index.py` and `/analyzer` to `/analyzer.html`.
