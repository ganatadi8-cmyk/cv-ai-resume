# CV AI Studio – ATS Resume Builder & Resume Analyzer

Live site: [https://cv-ai-resume-roan.vercel.app/](https://cv-ai-resume-roan.vercel.app/)  
Direct Resume Analyzer page: [https://cv-ai-resume-roan.vercel.app/analyzer](https://cv-ai-resume-roan.vercel.app/analyzer)

## Features

- **ATS Resume Builder (FastAPI + Vanilla JS)**:
  - **Import-First & Multi-Version**: Import `.docx`, text-based `.pdf`, or `.txt` resumes (or paste text) into collapsible sections with a live `X of 7 sections complete` indicator and multiple browser-saved versions (`New`, `Rename`, `Duplicate`, `Delete`).
  - **Duplicate Detection & Cleanup**: Automatically scans skills (canonical aliases like `JS` / `JavaScript`, `Node` / `Node.js`, `ReactJS` / `React`), bullets (`>= 85%` similarity side-by-side review), overlapping entries, and repeated PDF headers/footers with one-click exact cleanup and `Undo`.
  - **Truth-First AI Tailoring & Cover Letter**: Rewrites wording only (never inventing skills, employers, dates, or numbers) with Accept/Reject diff controls, a Job Match score & missing keyword list, and an optional truth-first Cover Letter generator.
  - **Live ATS Preview & Multi-Format Export**: Full-width 50/50 split preview across 3 single-column ATS templates (`Classic ATS`, `Modern Minimal`, `Compact Technical`), drag-and-drop or `↑`/`↓` reordering for sections and bullets, page-length warnings, ATS checklist, and export to **PDF**, **DOCX**, **TXT** (works offline), and **Print PDF**.
- **Resume Analyzer (Python / Flask + Gemini API)**:
  - Upload `.pdf` or `.docx` (max 5 MB) with an optional job description.
  - Extracts text cleanly on the server and deletes temporary files immediately — resumes and results are never stored.
  - Returns a 0–100 score ring, max 3 strengths, max 3 weaknesses, missing keywords (when a job description is provided), and top 3 fixes.
  - Handles `503` / `429` from Gemini with 3 retries (`1s`, `2s`, `4s`), SHA-256 file-hash caching, and a per-IP limit of `5` analyses per hour.

## Folder Structure

```text
cv-ai-resume/
├── api/
│   └── index.py                 # Vercel Python serverless entrypoint
├── backend/
│   ├── analyzer_flask.py        # Flask Resume Analyzer app (CORS, rate limit, cache, Gemini)
│   ├── app/
│   │   ├── main.py              # FastAPI app + Flask WSGI bridge for /api/analyze
│   │   ├── api/routes.py        # Builder endpoints (/parse, /improve, /tailor, /cover-letter, /export-*)
│   │   ├── core/                # Config, rate limiting, cache, logging
│   │   ├── database/            # SQLite/PostgreSQL setup for builder cache
│   │   ├── schemas/             # Pydantic schemas
│   │   └── services/            # PDF/DOCX exporters, importer, AI coach, validators
│   ├── tests/                   # Pytest test suite
│   ├── pytest.ini
│   └── requirements.txt
├── frontend/
│   ├── index.html               # Main app (CV AI Studio Builder + PDF Analyzer)
│   ├── analyzer.html            # Standalone single-page Resume Analyzer (/analyzer)
│   ├── analyzer.js              # Reusable Resume Analyzer frontend controller
│   ├── app.js                   # Builder frontend controller
│   ├── duplicates.js            # Normalized duplicate detection, cleanup & undo logic
│   ├── versions.js              # Saved versions, TXT export, ATS checklist & page estimator
│   ├── logo.png                 # CV AI Studio icon & favicon assets
│   └── styles.css               # Responsive light/dark UI styles & full-width studio stage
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
GEMINI_MODEL=gemini-3.5-flash-lite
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

### Option 2: Full App (Builder + PDF Analyzer)
Start the backend API on port `8016`:

```bash
cd backend
python -m uvicorn app.main:app --reload --port 8016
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
python -m pytest -v
```

## Deploy to Vercel

1. Connect this repository in Vercel (or run `npx vercel --prod` from `cv-ai-resume/`).
2. In **Project Settings → Environment Variables**, set:
   - `GEMINI_API_KEY` (your server-side key)
   - `GEMINI_MODEL` (e.g. `gemini-3.5-flash-lite`)
   - Optional builder vars (`OPENAI_API_KEY`, `PARSE_MODEL`, `IMPROVE_MODEL`, `DATABASE_URL`)
3. `vercel.json` serves `frontend/` statically and routes `/api/(.*)` to `api/index.py` and `/analyzer` to `/analyzer.html`.
