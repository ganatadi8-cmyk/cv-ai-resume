from app.api import routes


def test_health_endpoint_returns_ok(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_analyzer_health_endpoint_returns_ok(client):
    response = client.get("/api/analyzer/health")
    assert response.status_code == 200
    assert response.json()["service"] == "resume-analyzer"


def test_tailor_requires_api_key_and_rejects_invalid_client_id(client):
    payload = {
        "job_description": "Need Python FastAPI SQL PostgreSQL backend engineer",
        "profile": {
            "full_name": "Alex Student",
            "headline": "Backend Developer",
            "email": "alex@example.com",
            "summary": "Built REST APIs with FastAPI and SQL.",
            "skills": ["Python", "FastAPI", "SQL"],
            "experience": [],
            "projects": [],
            "education": [],
        },
    }
    bad_client = client.post(
        "/api/tailor",
        headers={"X-Client-Id": "../bad"},
        json=payload,
    )
    assert bad_client.status_code == 400

    missing_key = client.post(
        "/api/tailor",
        headers={"X-Client-Id": "valid-user-1"},
        json=payload,
    )
    assert missing_key.status_code == 503


def test_builder_rate_limiting_returns_429(client, monkeypatch):
    import json
    import httpx

    monkeypatch.setenv("AI_REQUESTS_PER_HOUR", "2")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")

    sample_json = json.dumps(
        {
            "tailored_summary": "Backend student building Python and FastAPI APIs.",
            "tailored_experience": [
                {
                    "role": "Backend Intern",
                    "company": "Acme",
                    "location": "Remote",
                    "duration": "2024",
                    "bullets": ["Built FastAPI endpoints backed by PostgreSQL."],
                }
            ],
            "tailored_projects": [],
            "matched_keywords": ["Python", "FastAPI"],
            "missing_keywords": [],
            "tailoring_notes": ["Aligned summary to job description."],
        }
    )

    class FakeResp:
        status_code = 200
        is_success = True
        text = ""

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": sample_json}]}}]}

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResp())

    payload = {
        "job_description": "Need Python FastAPI SQL PostgreSQL backend intern",
        "profile": {
            "full_name": "Alex Student",
            "headline": "Backend Intern",
            "email": "alex@example.com",
            "summary": "Built FastAPI APIs.",
            "skills": ["Python", "FastAPI", "SQL"],
            "experience": [
                {
                    "role": "Backend Intern",
                    "company": "Acme",
                    "location": "Remote",
                    "duration": "2024",
                    "bullets": ["Developed FastAPI APIs."],
                }
            ],
            "projects": [],
            "education": [],
        },
    }

    for _ in range(2):
        ok = client.post("/api/tailor", headers={"X-Client-Id": "rate-user-1"}, json=payload)
        assert ok.status_code == 200

    limited = client.post("/api/tailor", headers={"X-Client-Id": "rate-user-1"}, json=payload)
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
