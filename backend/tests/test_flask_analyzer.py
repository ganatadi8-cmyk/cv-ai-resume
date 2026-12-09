import io
import json
import zipfile

import httpx

import analyzer_flask
from app.schemas.ai import ResumeProfileInput
from app.services.pdf_exporter import render_resume_pdf


def _sample_pdf_bytes() -> bytes:
    profile = ResumeProfileInput(
        full_name="Alex Student",
        headline="Backend Developer",
        email="alex@example.com",
        summary="Python developer building FastAPI and SQL APIs.",
        skills=["Python", "FastAPI", "SQL", "Git"],
        experience=[],
        projects=[],
        education=[],
    )
    return render_resume_pdf(profile)


def _sample_docx_bytes() -> bytes:
    buf = io.BytesIO()
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>"
        "<w:p><w:r><w:t>Alex Student - Software Engineer</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Skills: Python, Flask, SQL, REST APIs</w:t></w:r></w:p>"
        "</w:body>"
        "</w:document>"
    )
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()


class FakeResponse:
    def __init__(self, status_code: int, data: dict | None = None, text: str = ""):
        self.status_code = status_code
        self._data = data or {}
        self.text = text

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self) -> dict:
        return self._data


def test_flask_analyze_pdf_strips_fences_and_omits_keywords_without_jd(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    fenced_payload = (
        "```json\n"
        + json.dumps(
            {
                "score": 84,
                "strengths": ["Clear Python skills", "Good SQL background", "Clean layout", "Extra ignored"],
                "weaknesses": ["Missing metrics", "Short summary"],
                "missing_keywords": ["Should be ignored when no JD"],
                "top_fixes": ["Add project numbers", "Show GitHub links", "Expand experience bullets"],
            }
        )
        + "\n```"
    )
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": fenced_payload}]}}]})

    monkeypatch.setattr(httpx, "post", fake_post)

    response = client.post(
        "/api/analyze",
        files={"resume": ("resume.pdf", _sample_pdf_bytes(), "application/pdf")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["score"] == 84
    assert len(body["strengths"]) == 3
    assert len(body["weaknesses"]) == 2
    assert body["missing_keywords"] == []
    assert len(body["top_fixes"]) == 3
    assert body["cached"] is False
    assert "gemini-2.5-flash:generateContent" in calls[0]


def test_flask_analyze_docx_with_jd_and_file_hash_cache(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")

    payload = json.dumps(
        {
            "score": 78,
            "strengths": ["Strong Python & Flask base"],
            "weaknesses": ["No cloud experience listed"],
            "missing_keywords": ["Docker", "AWS"],
            "top_fixes": ["Add Docker to a project"],
        }
    )
    call_count = 0

    def fake_post(url, headers=None, json=None, timeout=None):
        nonlocal call_count
        call_count += 1
        return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": payload}]}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    docx_bytes = _sample_docx_bytes()

    flask_client = analyzer_flask.analyzer_app.test_client()
    first = flask_client.post(
        "/api/analyze",
        data={
            "resume": (io.BytesIO(docx_bytes), "resume.docx"),
            "job_description": "Need Python, Docker, and AWS",
        },
        content_type="multipart/form-data",
    )
    assert first.status_code == 200
    assert first.get_json()["missing_keywords"] == ["Docker", "AWS"]
    assert first.get_json()["cached"] is False

    second = flask_client.post(
        "/api/analyze",
        data={
            "resume": (io.BytesIO(docx_bytes), "resume.docx"),
            "job_description": "Need Python, Docker, and AWS",
        },
        content_type="multipart/form-data",
    )
    assert second.status_code == 200
    assert second.get_json()["cached"] is True
    assert call_count == 1


def test_flask_rejects_unreadable_or_oversized_files(client):
    bad_ext = client.post(
        "/api/analyze",
        files={"resume": ("notes.png", b"hello world resume content", "image/png")},
    )
    assert bad_ext.status_code == 400
    assert bad_ext.json()["error"] == "Could not read this file. Try another."

    corrupt_pdf = client.post(
        "/api/analyze",
        files={"resume": ("scan.pdf", b"%PDF-1.4\n", "application/pdf")},
    )
    assert corrupt_pdf.status_code == 400
    assert corrupt_pdf.json()["error"] == "Could not read this file. Try another."

    too_big = client.post(
        "/api/analyze",
        files={"resume": ("huge.pdf", b"%PDF-1.4" + b"a" * (5 * 1024 * 1024 + 5), "application/pdf")},
    )
    assert too_big.status_code == 413


def test_flask_retries_503_and_429_with_1_2_4_backoff(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    sleeps = []
    monkeypatch.setattr(analyzer_flask.time, "sleep", lambda sec: sleeps.append(sec))

    def always_busy(url, headers=None, json=None, timeout=None):
        return FakeResponse(503, text="overloaded")

    monkeypatch.setattr(httpx, "post", always_busy)

    resp = client.post(
        "/api/analyze",
        files={"resume": ("resume.pdf", _sample_pdf_bytes(), "application/pdf")},
    )
    assert resp.status_code == 503
    assert resp.json()["error"] == "Server is busy. Please try again in a minute."
    assert sleeps == [1, 2, 4]


def test_flask_404_returns_friendly_generic_error(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "wrong-model-name")
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(404, text="model not found secret stacktrace"),
    )

    resp = client.post(
        "/api/analyze",
        files={"resume": ("resume.pdf", _sample_pdf_bytes(), "application/pdf")},
    )
    assert resp.status_code == 500
    assert resp.json()["error"] == "Something went wrong"


def test_flask_rate_limit_5_per_hour_by_ip(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    payload = json.dumps(
        {
            "score": 80,
            "strengths": ["Clear structure"],
            "weaknesses": ["Few numbers"],
            "missing_keywords": [],
            "top_fixes": ["Add metrics"],
        }
    )
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": payload}]}}]}),
    )

    flask_client = analyzer_flask.analyzer_app.test_client()
    pdf_bytes = _sample_pdf_bytes()

    for idx in range(5):
        ok = flask_client.post(
            "/api/analyze",
            headers={"X-Forwarded-For": "203.0.113.9"},
            data={"resume": (io.BytesIO(pdf_bytes), f"r{idx}.pdf")},
            content_type="multipart/form-data",
        )
        assert ok.status_code == 200

    limited = flask_client.post(
        "/api/analyze",
        headers={"X-Forwarded-For": "203.0.113.9"},
        data={"resume": (io.BytesIO(pdf_bytes), "r6.pdf")},
        content_type="multipart/form-data",
    )
    assert limited.status_code == 429
    assert limited.get_json()["error"] == "Limit reached. Try again later."

    other_ip = flask_client.post(
        "/api/analyze",
        headers={"X-Forwarded-For": "203.0.113.10"},
        data={"resume": (io.BytesIO(pdf_bytes), "other.pdf")},
        content_type="multipart/form-data",
    )
    assert other_ip.status_code == 200


def test_flask_accepts_legacy_gemini_env_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("RESUME_ANALYZER", "legacy-vercel-key")
    payload = json.dumps(
        {
            "score": 81,
            "strengths": ["Clean Python portfolio"],
            "weaknesses": ["Add quantified metrics"],
            "missing_keywords": [],
            "top_fixes": ["Quantify API latency gains"],
        }
    )
    captured = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured["key"] = (headers or {}).get("x-goog-api-key")
        return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": payload}]}}]})

    monkeypatch.setattr(httpx, "post", fake_post)
    flask_client = analyzer_flask.analyzer_app.test_client()
    resp = flask_client.post(
        "/api/analyze",
        data={"resume": (io.BytesIO(_sample_pdf_bytes()), "resume.pdf")},
        content_type="multipart/form-data",
    )
    assert resp.status_code == 200
    assert captured["key"] == "legacy-vercel-key"


def test_flask_returns_full_interview_kit_and_7_day_study_plan_and_accepts_txt(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    payload = json.dumps(
        {
            "score": 88,
            "strengths": ["Strong Python & FastAPI foundation"],
            "weaknesses": ["No cloud Kubernetes project listed"],
            "missing_keywords": ["Kubernetes"],
            "top_fixes": ["Highlight container orchestration practice"],
            "matched_skills": ["Python", "FastAPI", "SQL"],
            "ai_summary": "Candidate aligns well with Python and FastAPI requirements.",
            "job_alignment_advice": ["Lead with FastAPI project architecture."],
            "interview_questions": [
                {
                    "question": "How do you validate API schemas in FastAPI?",
                    "why_it_matters": "Tests backend reliability habits.",
                    "strong_answer_points": ["Mention Pydantic models", "Mention HTTP status codes"],
                }
            ],
            "answer_strategy": ["Use STAR structure for debugging stories."],
            "study_plan": [f"Day {d}: Practice backend & Kubernetes basics." for d in range(1, 8)],
            "recruiter_pitch": "I am a backend developer experienced in Python, FastAPI, and SQL.",
        }
    )
    monkeypatch.setattr(
        httpx,
        "post",
        lambda *args, **kwargs: FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": payload}]}}]}),
    )

    resp = client.post(
        "/api/analyze",
        files={"resume": ("resume.txt", b"Alex Student\nPython FastAPI SQL developer building APIs.", "text/plain")},
        data={"job_description": "Seeking Python FastAPI SQL Kubernetes backend intern"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["matched_skills"] == ["Python", "FastAPI", "SQL"]
    assert "Candidate aligns well" in body["ai_summary"]
    assert len(body["interview_questions"]) == 1
    assert len(body["study_plan"]) == 7
    assert body["recruiter_pitch"].startswith("I am a backend developer")
