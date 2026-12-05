from app.api import routes
from app.schemas.ai import AICoachOutput, InterviewQuestion
from app.services.ai_coach import AICoachGenerationError


def fake_openai_guidance(*args, **kwargs):
    return AICoachOutput(
        ai_summary="AI-generated summary for this candidate and job description.",
        resume_recommendations=[
            "AI-generated resume recommendation focused on the uploaded resume.",
            "AI-generated recommendation about project evidence.",
            "AI-generated recommendation about missing skill proof.",
            "AI-generated recommendation about quantified impact.",
        ],
        job_alignment_advice=[
            "AI-generated advice connecting the resume to the target job.",
            "AI-generated advice about demonstrated backend skills.",
            "AI-generated advice about honest preparation for missing skills.",
        ],
        interview_questions=[
            InterviewQuestion(
                question=f"AI-generated technical question {index} tailored to this resume.",
                why_it_matters=f"AI-generated reason question {index} is relevant.",
                strong_answer_points=[
                    "AI-generated answer point one.",
                    "AI-generated answer point two.",
                ],
            )
            for index in range(1, 6)
        ],
        answer_strategy=[
            "AI-generated answer strategy one.",
            "AI-generated answer strategy two.",
            "AI-generated answer strategy three.",
            "AI-generated answer strategy four.",
        ],
        study_plan=[
            f"AI-generated day {index} study plan item." for index in range(1, 8)
        ],
        recruiter_pitch="AI-generated recruiter pitch.",
        ai_provider="openai:test-mock",
        ai_generated=True,
    )


def test_analyze_history_delete_flow(client, monkeypatch):
    monkeypatch.setattr(routes.coach, "generate", fake_openai_guidance)
    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    Internship developed Python automation scripts.
    """
    jd_text = "Need Python FastAPI SQL PostgreSQL Docker Git AWS CI/CD backend intern"

    response = client.post(
        "/api/analyze",
        files={"resume": ("resume.txt", resume_text, "text/plain")},
        data={"job_description": jd_text},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["match_score"] > 0
    assert "Python" in payload["matched_skills"]
    assert payload["ai_summary"]
    assert payload["interview_questions"]
    assert payload["answer_strategy"]
    assert payload["study_plan"]
    assert payload["recruiter_pitch"]
    assert payload["ai_generated"] is True
    assert payload["ai_provider"] == "openai:test-mock"

    analysis_id = payload["id"]
    assert client.get("/api/analyses").status_code == 200
    assert client.get(f"/api/analyses/{analysis_id}").status_code == 200
    kit_response = client.get(f"/api/analyses/{analysis_id}/interview-kit")
    assert kit_response.status_code == 200
    assert kit_response.json()["analysis_id"] == analysis_id
    assert client.delete(f"/api/analyses/{analysis_id}").status_code == 204
    assert client.get(f"/api/analyses/{analysis_id}").status_code == 404


def test_analyze_requires_openai_api_key(client):
    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    Internship developed Python automation scripts.
    """

    response = client.post(
        "/api/analyze",
        files={"resume": ("resume.txt", resume_text, "text/plain")},
        data={"job_description": "Need Python FastAPI SQL backend intern"},
    )

    assert response.status_code == 503
    assert "OPENAI_API_KEY is required" in response.json()["detail"]


def test_analyze_returns_openai_quota_error(client, monkeypatch):
    def raise_quota_error(*args, **kwargs):
        raise AICoachGenerationError(
            "OpenAI quota is unavailable for this API key. Check billing/quota or use another key."
        )

    monkeypatch.setattr(routes.coach, "generate", raise_quota_error)
    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    Internship developed Python automation scripts.
    """

    response = client.post(
        "/api/analyze",
        files={"resume": ("resume.txt", resume_text, "text/plain")},
        data={"job_description": "Need Python FastAPI SQL backend intern"},
    )

    assert response.status_code == 502
    assert "OpenAI quota is unavailable" in response.json()["detail"]


def test_health_endpoint_returns_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyze_supports_gemini_api_key(client, monkeypatch):
    import json
    import httpx
    from app.schemas.ai import AICoachOutput, InterviewQuestion

    sample_output = AICoachOutput(
        ai_summary="Candidate matches Python and FastAPI requirements with SQL gaps to address.",
        resume_recommendations=[
            "Highlight FastAPI endpoints and PostgreSQL schemas in Projects.",
            "Quantify API latency improvements in your Internship bullets.",
            "Add a small proof project if you have used Docker in coursework.",
            "Reorder Skills to place Python, FastAPI, and SQL first.",
        ],
        job_alignment_advice=[
            "Emphasize your REST API work with FastAPI during screening.",
            "Connect your Python automation scripts to backend service reliability.",
            "Frame cloud container skills as preparation goals unless used in a project.",
        ],
        interview_questions=[
            InterviewQuestion(
                question=f"How did you structure database queries in your FastAPI project {i}?",
                why_it_matters=f"Tests practical backend database understanding ({i}).",
                strong_answer_points=[
                    "Describe SQLAlchemy session management.",
                    "Explain indexing or schema design choices.",
                ],
            )
            for i in range(1, 6)
        ],
        answer_strategy=[
            "Lead with the concrete REST API architecture you built.",
            "Explain measurable impact from your internship scripts.",
            "Use STAR structure when walking through debugging issues.",
            "Be honest about missing tools and share how you practice them.",
        ],
        study_plan=[f"Day {i}: Practice backend concepts and system design." for i in range(1, 8)],
        recruiter_pitch="I am a CS student experienced in Python, FastAPI, and SQL backend APIs.",
    )
    valid_json = json.dumps(sample_output.model_dump(exclude={"ai_provider", "ai_generated"}))
    calls = []

    class FakeResponse:
        def __init__(self, status_code, data=None, text=""):
            self.status_code = status_code
            self._data = data or {}
            self.text = text

        @property
        def is_success(self):
            return 200 <= self.status_code < 300

        def json(self):
            return self._data

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "headers": headers, "json": json})
        if len(calls) == 1:
            return FakeResponse(503, text="high demand")
        if len(calls) == 2:
            return FakeResponse(404, text="model not found")
        return FakeResponse(
            200,
            {"candidates": [{"content": {"parts": [{"text": valid_json}]}}]},
        )

    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setattr(httpx, "post", fake_post)

    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    Internship developed Python automation scripts.
    """
    response = client.post(
        "/api/analyze",
        files={"resume": ("resume.txt", resume_text, "text/plain")},
        data={"job_description": "Need Python FastAPI SQL PostgreSQL Docker AWS backend intern"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["ai_generated"] is True
    assert payload["ai_provider"].startswith("gemini:")
    assert len(calls) == 3
    assert calls[0]["headers"]["x-goog-api-key"] == "test-gemini-key"


def test_analyses_are_isolated_per_client_id(client, monkeypatch):
    monkeypatch.setattr(routes.coach, "generate", fake_openai_guidance)
    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    Internship developed Python automation scripts.
    """
    jd_text = "Need Python FastAPI SQL PostgreSQL backend intern"

    res_a = client.post(
        "/api/analyze",
        headers={"X-Client-Id": "browser-a"},
        files={"resume": ("gana.txt", resume_text, "text/plain")},
        data={"job_description": jd_text},
    )
    assert res_a.status_code == 200
    id_a = res_a.json()["id"]

    res_b = client.post(
        "/api/analyze",
        headers={"X-Client-Id": "browser-b"},
        files={"resume": ("varun.txt", resume_text, "text/plain")},
        data={"job_description": jd_text},
    )
    assert res_b.status_code == 200

    list_a = client.get("/api/analyses", headers={"X-Client-Id": "browser-a"}).json()
    list_b = client.get("/api/analyses", headers={"X-Client-Id": "browser-b"}).json()
    list_anon = client.get("/api/analyses").json()

    assert [row["resume_filename"] for row in list_a] == ["gana.txt"]
    assert [row["resume_filename"] for row in list_b] == ["varun.txt"]
    assert list_anon == []
    assert client.get(f"/api/analyses/{id_a}", headers={"X-Client-Id": "browser-b"}).status_code == 404
    assert client.delete(f"/api/analyses/{id_a}", headers={"X-Client-Id": "browser-b"}).status_code == 404


def test_rejects_oversized_upload_and_invalid_client_id(client):
    bad_client = client.get("/api/analyses", headers={"X-Client-Id": "../bad"})
    assert bad_client.status_code == 400

    oversized = b"a" * (5 * 1024 * 1024 + 10)
    too_big = client.post(
        "/api/analyze",
        headers={"X-Client-Id": "valid-user-1"},
        files={"resume": ("huge.txt", oversized, "text/plain")},
        data={"job_description": "Need Python FastAPI SQL backend engineer"},
    )
    assert too_big.status_code == 413


def test_ai_rate_limiting_returns_429(client, monkeypatch):
    monkeypatch.setenv("AI_REQUESTS_PER_HOUR", "2")
    monkeypatch.setattr(routes.coach, "generate", fake_openai_guidance)
    resume_text = b"""
    Alex Student
    Email: alex@example.com
    Education Bachelor Computer Science
    Skills Python SQL PostgreSQL FastAPI Docker Git
    Projects built REST API with FastAPI and PostgreSQL database.
    """
    for _ in range(2):
        ok = client.post(
            "/api/analyze",
            headers={"X-Client-Id": "rate-user-1"},
            files={"resume": ("resume.txt", resume_text, "text/plain")},
            data={"job_description": "Need Python FastAPI SQL backend intern"},
        )
        assert ok.status_code == 200

    limited = client.post(
        "/api/analyze",
        headers={"X-Client-Id": "rate-user-1"},
        files={"resume": ("resume.txt", resume_text, "text/plain")},
        data={"job_description": "Need Python FastAPI SQL backend intern"},
    )
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_tailor_resume_preserves_facts_and_prevents_fabrication(client, monkeypatch):
    import json
    import httpx

    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    def fake_tailor_post(url, headers=None, json=None, timeout=None):
        ai_json = {
            "tailored_summary": "Backend-focused CS student experienced with Python, FastAPI, and PostgreSQL REST services.",
            "tailored_experience": [
                {
                    "role": "Invented Principal Architect",
                    "company": "Invented Google Corp",
                    "duration": "2010 - 2025",
                    "bullets": [
                        "Engineered 6 FastAPI endpoints for high-volume student search workflows",
                        "Indexed PostgreSQL queries cutting local lookup latency by 38%",
                    ],
                }
            ],
            "tailored_projects": [
                {
                    "name": "Fake Project Name",
                    "tech": "Fake Tech",
                    "bullets": ["Architected chunked PDF transfer service up to 100 MB"],
                }
            ],
            "matched_keywords": ["Python", "FastAPI", "PostgreSQL"],
            "missing_keywords": ["Kubernetes"],
            "tailoring_notes": ["Highlighted API engineering impact using action verbs."],
        }

        class FakeResp:
            status_code = 200
            is_success = True
            text = ""

            def json(self):
                import json as _json
                return {"candidates": [{"content": {"parts": [{"text": _json.dumps(ai_json)}]}}]}

        return FakeResp()

    monkeypatch.setattr(httpx, "post", fake_tailor_post)

    res = client.post(
        "/api/tailor",
        headers={"X-Client-Id": "tailor-user-1"},
        json={
            "profile": {
                "full_name": "Alex Student",
                "headline": "CS Senior",
                "email": "alex@example.com",
                "summary": "CS student building Python backends.",
                "skills": ["Python", "FastAPI", "PostgreSQL"],
                "experience": [
                    {
                        "role": "Backend Intern",
                        "company": "CampusLabs",
                        "duration": "May 2025 - Jul 2025",
                        "bullets": ["Built 6 FastAPI endpoints"],
                    }
                ],
                "projects": [
                    {
                        "name": "Smart Study Hub",
                        "tech": "React, Express, PostgreSQL",
                        "bullets": ["Built chunked PDF transfer up to 100 MB"],
                    }
                ],
                "education": [
                    {
                        "degree": "B.Tech CS",
                        "institution": "NIT",
                        "year": "2026",
                        "details": "8.6 CGPA",
                    }
                ],
                "template": "modern",
            },
            "job_description": "Seeking Backend Intern skilled in Python, FastAPI, PostgreSQL, and Kubernetes.",
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["tailored_experience"][0]["role"] == "Backend Intern"
    assert body["tailored_experience"][0]["company"] == "CampusLabs"
    assert body["tailored_experience"][0]["duration"] == "May 2025 - Jul 2025"
    assert body["tailored_projects"][0]["name"] == "Smart Study Hub"
    assert "Kubernetes" in body["missing_keywords"]


def test_export_pdf_generates_selectable_single_column_pdf(client):
    import io
    from pypdf import PdfReader

    for template in ("classic", "modern", "compact"):
        res = client.post(
            "/api/export-pdf",
            json={
                "full_name": "Alex Student",
                "headline": "Backend Engineering Intern",
                "email": "alex@example.com",
                "phone": "+1 555-0140",
                "location": "Remote",
                "links": ["github.com/alex"],
                "summary": "Built reliable FastAPI and PostgreSQL backends.",
                "skills": ["Python", "FastAPI", "PostgreSQL"],
                "experience": [
                    {
                        "role": "Backend Intern",
                        "company": "CampusLabs",
                        "duration": "2025",
                        "bullets": ["Reduced query latency by 38% using indexes"],
                    }
                ],
                "projects": [
                    {
                        "name": "Smart Study Hub",
                        "tech": "React, PostgreSQL",
                        "bullets": ["Added chunked 100 MB PDF uploads"],
                    }
                ],
                "education": [
                    {
                        "degree": "B.Tech CS",
                        "institution": "NIT",
                        "year": "2026",
                        "details": "CGPA 8.6",
                    }
                ],
                "template": template,
            },
        )
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        reader = PdfReader(io.BytesIO(res.content))
        extracted = "\n".join(page.extract_text() or "" for page in reader.pages)
        assert "Alex Student" in extracted
        assert "CampusLabs" in extracted
        assert "Smart Study Hub" in extracted


def test_parse_uploaded_resume_extracts_contact_and_skills(client):
    res = client.post(
        "/api/parse-resume",
        files={
            "resume": (
                "cv.txt",
                b"Alex Student\nalex@example.com\nSKILLS\nProgramming: Python, FastAPI, React, Docker, PostgreSQL",
                "text/plain",
            )
        },
    )
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == "Alex Student"
    assert data["contact"]["email"] == "alex@example.com"
    assert "Python" in data["skills"]["all"]
    assert "React" in data["skills"]["all"]
