from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from flask import Flask, Response, jsonify, request
from flask_cors import CORS
from pypdf import PdfReader
from werkzeug.exceptions import RequestEntityTooLarge

logger = logging.getLogger("resume_analyzer")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    logger.addHandler(handler)
logger.setLevel(logging.INFO)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
RETRY_WAITS_SECONDS = (1, 2, 4)
RATE_LIMIT_WINDOW_SECONDS = 3600
MAX_CACHE_ENTRIES = 200
W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

_STATE_LOCK = threading.Lock()
_IP_REQUEST_TIMES: dict[str, deque[float]] = defaultdict(deque)
_RESULT_CACHE: OrderedDict[str, dict[str, Any]] = OrderedDict()


def _load_local_env() -> None:
    """Load key=value pairs from .env without overriding real environment variables."""
    if os.getenv("APP_ENV") == "test":
        return
    root_dir = Path(__file__).resolve().parent.parent
    for candidate in (root_dir / ".env", Path(__file__).resolve().parent / ".env"):
        if not candidate.is_file():
            continue
        try:
            for raw_line in candidate.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = value
        except OSError:
            continue


def reset_analyzer_state() -> None:
    """Clear in-memory rate limits and cached analyses (useful for tests)."""
    with _STATE_LOCK:
        _IP_REQUEST_TIMES.clear()
        _RESULT_CACHE.clear()


def _get_cors_origins() -> list[str] | str:
    raw = os.getenv("CORS_ORIGINS", "").strip()
    if raw:
        origins = [item.strip() for item in raw.split(",") if item.strip()]
        return origins if len(origins) > 1 else (origins[0] if origins else "*")
    if os.getenv("VERCEL"):
        return ["https://cv-ai-resume-roan.vercel.app"]
    return "*"


def _get_client_ip() -> str:
    forwarded = request.headers.get("X-Forwarded-For", "")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    return (request.remote_addr or "unknown").strip()


def _check_and_record_rate_limit(client_ip: str) -> bool:
    """Return True if within limit (5/hour by default), False when exceeded."""
    limit = max(1, int(os.getenv("ANALYZER_RATE_LIMIT_PER_HOUR", "5")))
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    with _STATE_LOCK:
        bucket = _IP_REQUEST_TIMES[client_ip]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


def _extract_pdf_text(file_path: str) -> str:
    with open(file_path, "rb") as handle:
        header = handle.read(16)
    if not header.lstrip().startswith(b"%PDF-"):
        raise ValueError("Invalid PDF signature")

    reader = PdfReader(file_path)
    pages_text = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages_text)


def _extract_docx_text(file_path: str) -> str:
    if not zipfile.is_zipfile(file_path):
        raise ValueError("Invalid DOCX zip container")

    paragraphs: list[str] = []
    with zipfile.ZipFile(file_path) as archive:
        if "word/document.xml" not in archive.namelist():
            raise ValueError("Missing word/document.xml")

        xml_names = ["word/document.xml"] + sorted(
            name
            for name in archive.namelist()
            if re.match(r"^word/(header|footer)\d*\.xml$", name)
        )
        for name in xml_names:
            root = ET.fromstring(archive.read(name))
            for para in root.iter(f"{W_NS}p"):
                chunks = [
                    elem.text
                    for elem in para.iter(f"{W_NS}t")
                    if elem.text
                ]
                line = "".join(chunks).strip()
                if line:
                    paragraphs.append(line)

    return "\n".join(paragraphs)


def extract_resume_text_from_bytes(file_bytes: bytes, extension: str) -> str:
    """Write bytes to a temp file, extract plain text, and delete the temp file immediately."""
    temp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix="resume_",
            suffix=extension,
            delete=False,
        ) as temp_file:
            temp_file.write(file_bytes)
            temp_path = temp_file.name

        if extension == ".pdf":
            raw_text = _extract_pdf_text(temp_path)
        elif extension == ".docx":
            raw_text = _extract_docx_text(temp_path)
        elif extension == ".txt":
            raw_text = Path(temp_path).read_text(encoding="utf-8", errors="ignore")
        else:
            raise ValueError(f"Unsupported extension: {extension}")
    finally:
        if temp_path and os.path.exists(temp_path):
            try:
                os.unlink(temp_path)
            except OSError:
                logger.warning("Failed to remove temporary upload file.")

    cleaned = re.sub(r"[ \t]+", " ", raw_text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    non_space_chars = len(re.sub(r"\s+", "", cleaned))
    if non_space_chars < 20:
        raise ValueError("Extracted resume text is too short or empty (possibly scanned image)")
    return cleaned


def _strip_code_fences(raw_text: str) -> str:
    text = raw_text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    if not text.startswith("{"):
        match = re.search(r"\{[\s\S]*\}", text)
        if match:
            text = match.group(0)
    return text.strip()


def _clean_string_list(value: Any, limit: int | None = None) -> list[str]:
    if not isinstance(value, list):
        return []
    cleaned: list[str] = []
    for item in value:
        text = re.sub(r"\s+", " ", str(item or "")).strip()
        if text:
            cleaned.append(text)
        if limit is not None and len(cleaned) >= limit:
            break
    return cleaned


def _normalize_interview_questions(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    questions: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        q_text = re.sub(r"\s+", " ", str(item.get("question") or "")).strip()
        why_text = re.sub(r"\s+", " ", str(item.get("why_it_matters") or "")).strip()
        points = _clean_string_list(item.get("strong_answer_points"), limit=4)
        if q_text:
            questions.append(
                {
                    "question": q_text,
                    "why_it_matters": why_text,
                    "strong_answer_points": points,
                }
            )
        if len(questions) >= 6:
            break
    return questions


def _normalize_gemini_result(raw_text: str, has_jd: bool) -> dict[str, Any]:
    cleaned_json = _strip_code_fences(raw_text)
    parsed = json.loads(cleaned_json)
    if not isinstance(parsed, dict):
        raise ValueError("Gemini output is not a JSON object")

    raw_score = parsed.get("score", 0)
    try:
        score = max(0, min(100, int(round(float(raw_score)))))
    except (TypeError, ValueError) as exc:
        raise ValueError("Gemini output has invalid score") from exc

    strengths = _clean_string_list(parsed.get("strengths"), limit=3)
    weaknesses = _clean_string_list(parsed.get("weaknesses"), limit=3)
    missing_keywords = (
        _clean_string_list(parsed.get("missing_keywords"), limit=12)
        if has_jd
        else []
    )
    top_fixes = _clean_string_list(parsed.get("top_fixes"), limit=3)

    if not strengths or not weaknesses or not top_fixes:
        raise ValueError("Gemini output missing required lists")

    ai_summary = re.sub(r"\s+", " ", str(parsed.get("ai_summary") or "")).strip()
    matched_skills = _clean_string_list(parsed.get("matched_skills"), limit=15)
    job_alignment_advice = _clean_string_list(parsed.get("job_alignment_advice"), limit=5)
    interview_questions = _normalize_interview_questions(parsed.get("interview_questions"))
    answer_strategy = _clean_string_list(parsed.get("answer_strategy"), limit=5)
    study_plan = _clean_string_list(parsed.get("study_plan"), limit=7)
    recruiter_pitch = re.sub(r"\s+", " ", str(parsed.get("recruiter_pitch") or "")).strip()

    return {
        "score": score,
        "strengths": strengths,
        "weaknesses": weaknesses,
        "missing_keywords": missing_keywords,
        "top_fixes": top_fixes,
        "matched_skills": matched_skills,
        "ai_summary": ai_summary,
        "job_alignment_advice": job_alignment_advice,
        "interview_questions": interview_questions,
        "answer_strategy": answer_strategy,
        "study_plan": study_plan,
        "recruiter_pitch": recruiter_pitch,
    }


def _build_prompt(resume_text: str, job_description: str) -> str:
    max_resume_chars = max(2000, int(os.getenv("ANALYZER_MAX_RESUME_CHARS", "12000")))
    max_jd_chars = max(500, int(os.getenv("ANALYZER_MAX_JD_CHARS", "4000")))
    trimmed_resume = resume_text[:max_resume_chars]
    trimmed_jd = job_description.strip()[:max_jd_chars]

    jd_section = (
        f"\nJob Description:\n{trimmed_jd}\n"
        if trimmed_jd
        else "\nJob Description: None provided (return missing_keywords as [] and base interview prep & 7-day study plan on the candidate's target role and weak spots).\n"
    )
    return (
        "You are an expert career coach and resume analyzer. Use clear, beginner-friendly English. "
        "NEVER invent skills, companies, dates, or achievements the candidate did not include.\n"
        "Return ONLY valid JSON matching this exact shape:\n"
        '{"score": number, "strengths": [], "weaknesses": [], "missing_keywords": [], "top_fixes": [], '
        '"matched_skills": [], "ai_summary": "", "job_alignment_advice": [], '
        '"interview_questions": [{"question": "", "why_it_matters": "", "strong_answer_points": ["", ""]}], '
        '"answer_strategy": [], "study_plan": [], "recruiter_pitch": ""}\n'
        "Rules:\n"
        "- score: integer 0 to 100\n"
        "- strengths: max 3 short one-line bullets\n"
        "- weaknesses: max 3 short one-line bullets\n"
        "- missing_keywords: missing skills vs job description, or [] if no job description\n"
        "- top_fixes: 3 short one-line improvements\n"
        "- matched_skills: key skills demonstrated in the resume\n"
        "- ai_summary: 2-3 sentence tailored fit summary separating strengths from gaps\n"
        "- job_alignment_advice: 3 concise bullets connecting candidate experience to the role\n"
        "- interview_questions: 5 tailored questions, each with why_it_matters and 2 strong_answer_points from their resume\n"
        "- answer_strategy: 4 practical bullets for answering interviews\n"
        "- study_plan: exactly 7 items formatted 'Day 1: ...' through 'Day 7: ...' targeting gaps & interview prep\n"
        "- recruiter_pitch: 2-3 sentence spoken pitch grounded in real resume experience\n"
        f"{jd_section}"
        f"\nResume:\n{trimmed_resume}"
    )


class GeminiBusyError(RuntimeError):
    """Raised when Gemini remains overloaded (429/503) after retries."""


class GeminiUnexpectedError(RuntimeError):
    """Raised on configuration, 404, parse, or other upstream failures."""


def _get_gemini_api_key() -> str:
    for env_name in ("GEMINI_API_KEY", "Gemini_API_Key_3", "Gemini_API_Key", "RESUME_ANALYZER"):
        val = os.getenv(env_name, "").strip()
        if val:
            return val
    return ""


def _call_gemini_analyzer(resume_text: str, job_description: str) -> dict[str, Any]:
    api_key = _get_gemini_api_key()
    model = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"
    if not api_key:
        logger.error("GEMINI_API_KEY is not configured in environment.")
        raise GeminiUnexpectedError("Missing GEMINI_API_KEY")

    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{quote(model, safe='')}:generateContent"
    )
    payload = {
        "contents": [{"parts": [{"text": _build_prompt(resume_text, job_description)}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    has_jd = bool(job_description.strip())
    last_status = 0

    for attempt in range(len(RETRY_WAITS_SECONDS) + 1):
        try:
            response = httpx.post(url, headers=headers, json=payload, timeout=30.0)
        except httpx.RequestError as exc:
            logger.error("Gemini network error (attempt %d): %s", attempt + 1, type(exc).__name__)
            if attempt < len(RETRY_WAITS_SECONDS):
                time.sleep(RETRY_WAITS_SECONDS[attempt])
                continue
            raise GeminiBusyError("Network timeout contacting Gemini") from exc

        last_status = response.status_code
        if last_status in (429, 503):
            logger.warning(
                "Gemini temporary error status=%d (attempt %d/%d)",
                last_status,
                attempt + 1,
                len(RETRY_WAITS_SECONDS) + 1,
            )
            if attempt < len(RETRY_WAITS_SECONDS):
                time.sleep(RETRY_WAITS_SECONDS[attempt])
                continue
            raise GeminiBusyError(f"Gemini returned {last_status} after retries")

        if not response.is_success:
            logger.error(
                "Gemini API error status=%d model=%s body=%s",
                last_status,
                model,
                response.text[:300],
            )
            raise GeminiUnexpectedError(f"Gemini error status {last_status}")

        try:
            data = response.json()
            text_out = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            return _normalize_gemini_result(text_out, has_jd=has_jd)
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            logger.error("Failed to parse Gemini JSON output: %s", exc)
            raise GeminiUnexpectedError("Invalid Gemini JSON response") from exc

    raise GeminiBusyError(f"Gemini failed with status {last_status}")


def create_analyzer_app() -> Flask:
    """Create and configure the Flask Resume Analyzer WSGI app."""
    _load_local_env()

    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
    CORS(app, resources={r"/api/*": {"origins": _get_cors_origins()}})

    @app.after_request
    def _security_headers(response: Response) -> Response:
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.errorhandler(RequestEntityTooLarge)
    def _handle_too_large(_err: RequestEntityTooLarge):
        return jsonify({"error": "File is too large. Max size is 5 MB."}), 413

    @app.get("/api/analyzer/health")
    @app.get("/health")
    def analyzer_health():
        return jsonify({"status": "ok", "service": "resume-analyzer"})

    @app.post("/api/analyze")
    def analyze_resume():
        upload = request.files.get("resume") or request.files.get("file")
        if upload is None or not upload.filename:
            return jsonify({"error": "Could not read this file. Try another."}), 400

        ext = Path(upload.filename).suffix.lower()
        if ext not in ALLOWED_EXTENSIONS:
            return jsonify({"error": "Could not read this file. Try another."}), 400

        file_bytes = upload.read(MAX_UPLOAD_BYTES + 1)
        if not file_bytes:
            return jsonify({"error": "Could not read this file. Try another."}), 400
        if len(file_bytes) > MAX_UPLOAD_BYTES:
            return jsonify({"error": "File is too large. Max size is 5 MB."}), 413

        try:
            resume_text = extract_resume_text_from_bytes(file_bytes, ext)
        except Exception as exc:
            logger.info("Rejected unreadable resume (%s): %s", ext, type(exc).__name__)
            return jsonify({"error": "Could not read this file. Try another."}), 400

        client_ip = _get_client_ip()
        if not _check_and_record_rate_limit(client_ip):
            return jsonify({"error": "Limit reached. Try again later."}), 429

        job_description = (request.form.get("job_description") or "").strip()
        file_hash = hashlib.sha256(file_bytes).hexdigest()
        jd_hash = hashlib.sha256(job_description.lower().encode("utf-8")).hexdigest()
        cache_key = f"{file_hash}:{jd_hash}"

        with _STATE_LOCK:
            cached = _RESULT_CACHE.get(cache_key)
            if cached is not None:
                _RESULT_CACHE.move_to_end(cache_key)
                return jsonify({**cached, "cached": True}), 200

        try:
            result = _call_gemini_analyzer(resume_text, job_description)
        except GeminiBusyError:
            return jsonify({"error": "Server is busy. Please try again in a minute."}), 503
        except GeminiUnexpectedError:
            return jsonify({"error": "Something went wrong"}), 500
        except Exception as exc:
            logger.error("Unexpected analyzer failure: %s", type(exc).__name__)
            return jsonify({"error": "Something went wrong"}), 500

        with _STATE_LOCK:
            _RESULT_CACHE[cache_key] = result
            while len(_RESULT_CACHE) > MAX_CACHE_ENTRIES:
                _RESULT_CACHE.popitem(last=False)

        return jsonify({**result, "cached": False}), 200

    return app


analyzer_app = create_analyzer_app()


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5000"))
    analyzer_app.run(host="0.0.0.0", port=port, debug=False)
