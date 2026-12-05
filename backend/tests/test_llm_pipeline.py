import json

import httpx


class _FakeResp:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload or {}
        self.text = text

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    def json(self):
        return self._payload


def _gemini_envelope(obj: dict) -> _FakeResp:
    return _FakeResp(
        200,
        {"candidates": [{"content": {"parts": [{"text": json.dumps(obj)}]}}]},
    )


def test_parse_llm_uses_temp_zero_validates_retries_and_caches(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("PARSE_MODEL", "gemini-3.5-flash-lite")

    calls = []
    valid_parsed = {
        "name": "Alex Student",
        "contact": {"phone": "9502571987", "email": "alex@example.com", "linkedin": "", "github": "", "location": "", "portfolio": "", "links": []},
        "summary": "Mechanical student skilled in Python.",
        "education": [{"institution": "GMRIT", "degree": "B.Tech", "start": "2022", "end": "2026", "score": "CGPA: 7.75 / 10"}],
        "experience": [],
        "projects": [],
        "skills": {"categories": {"Programming": ["Python"]}, "all": ["Python"]},
        "certifications": [],
        "interests": {"hobbies": [], "interests": []},
        "additional_sections": [],
    }
    bad_parsed = {
        **valid_parsed,
        "skills": {"categories": {"Programming": ["Python", "HallucinatedRust"]}, "all": ["Python", "HallucinatedRust"]},
    }

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append({"url": url, "body": json})
        if len(calls) == 1:
            return _gemini_envelope(bad_parsed)
        return _gemini_envelope(valid_parsed)

    monkeypatch.setattr(httpx, "post", fake_post)

    raw_text = (
        "Alex Student\n9502571987 | alex@example.com\n"
        "SUMMARY\nMechanical student skilled in Python.\n"
        "EDUCATION\nGMRIT | B.Tech | 2022 - 2026 | CGPA: 7.75 / 10\n"
        "SKILLS\nProgramming: Python\n"
    )
    res1 = client.post("/api/parse", headers={"X-Client-Id": "cache-user-1"}, json={"raw_text": raw_text})
    assert res1.status_code == 200
    d1 = res1.json()
    assert d1["cache_hit"] is False
    assert d1["fallback_used"] is False
    assert "HallucinatedRust" not in d1["skills"]["all"]
    assert len(calls) == 2
    assert calls[0]["body"]["generationConfig"]["temperature"] == 0.0
    assert "previous output failed validation" in calls[1]["body"]["contents"][0]["parts"][0]["text"].lower()

    # Second identical call hits SHA-256 hash cache without invoking LLM
    res2 = client.post("/api/parse", headers={"X-Client-Id": "cache-user-1"}, json={"raw_text": raw_text})
    assert res2.status_code == 200
    assert res2.json()["cache_hit"] is True
    assert len(calls) == 2


def test_parse_rejects_oversized_text_input(client):
    huge = "Alex Student\n" + ("word " * 4500)
    res = client.post("/api/parse", json={"raw_text": huge})
    assert res.status_code == 413


def test_improve_validates_invariants_flags_inflated_verbs_and_retries(client, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key")
    monkeypatch.setenv("IMPROVE_MODEL", "gemini-3.8-flash")
    import time
    monkeypatch.setattr(time, "sleep", lambda *_: None)

    structured = {
        "name": "Alex Student",
        "contact": {"phone": "9502571987", "email": "alex@example.com", "linkedin": "", "github": "", "location": "", "portfolio": "", "links": []},
        "summary": "Built FastAPI endpoints.",
        "education": [{"institution": "GMRIT", "degree": "B.Tech", "start": "2022", "end": "2026", "score": "CGPA: 7.75 / 10"}],
        "experience": [
            {
                "company": "BHEL",
                "role": "Engineering Intern",
                "location": "Visakhapatnam",
                "start": "Jun 2024",
                "end": "Jul 2024",
                "bullets": ["Worked on 3 boiler fabrication assemblies"],
            }
        ],
        "projects": [],
        "skills": {"categories": {"Programming": ["Python", "SQL"]}, "all": ["Python", "SQL"]},
        "certifications": [{"name": "Python DS", "issuer": "IBM", "date": "Feb 2024", "credential_id": "9F4EATJ53LKM"}],
        "interests": {"hobbies": ["Yoga"], "interests": []},
        "additional_sections": [],
    }

    bad_improved = {
        "improved": {
            **structured,
            "experience": [{**structured["experience"][0], "bullets": ["Cut assembly cost by 99% across 3 boiler assemblies"]}],
        },
        "changes": [],
        "suggestions": [],
        "conflicts": [],
    }
    valid_improved = {
        "improved": {
            **structured,
            "summary": "Engineered FastAPI REST endpoints for backend systems.",
            "experience": [{**structured["experience"][0], "bullets": ["Led and executed 3 boiler fabrication assemblies"]}],
        },
        "changes": [
            {"id": "c1", "section": "summary", "index": 0, "field": "summary", "original": "Built FastAPI endpoints.", "improved": "Engineered FastAPI REST endpoints for backend systems.", "reason": "Stronger action verb matching JD.", "flagged_verbs": []},
            {"id": "c2", "section": "experience", "index": 0, "field": "bullet_0", "original": "Worked on 3 boiler fabrication assemblies", "improved": "Led and executed 3 boiler fabrication assemblies", "reason": "Clarified ownership.", "flagged_verbs": []},
        ],
        "suggestions": ["Review whether Led accurately reflects your intern scope."],
        "conflicts": [],
    }

    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(url)
        if len(calls) == 1:
            return _gemini_envelope(bad_improved)
        return _gemini_envelope(valid_improved)

    monkeypatch.setattr(httpx, "post", fake_post)

    res = client.post(
        "/api/improve",
        headers={"X-Client-Id": "improve-user-1"},
        json={"resume": structured, "job_description": "Seeking Python FastAPI SQL backend intern."},
    )
    assert res.status_code == 200
    body = res.json()
    assert len(calls) == 2
    assert body["fallback_used"] is False
    assert body["ats_score"]["score"] >= 0
    assert any(c["type"] == "verb_inflation" and "Led" in c["verbs"] and "Executed" in c["verbs"] for c in body["conflicts"])
    exp_change = next(ch for ch in body["changes"] if ch["section"] == "experience")
    assert "Led" in exp_change["flagged_verbs"]
    assert "Executed" in exp_change["flagged_verbs"]


def test_export_docx_generates_valid_docx_roundtrip(client):
    res = client.post(
        "/api/export-docx",
        json={
            "full_name": "Alex Student",
            "headline": "Backend Intern",
            "email": "alex@example.com",
            "phone": "9502571987",
            "summary": "Built FastAPI services.",
            "skills": ["Python", "SQL"],
            "skill_categories": {"Programming": ["Python", "SQL"]},
            "experience": [{"role": "Intern", "company": "BHEL", "location": "Vizag", "duration": "Jun 2024 - Jul 2024", "bullets": ["Built APIs"]}],
            "projects": [],
            "education": [{"institution": "GMRIT", "degree": "B.Tech", "year": "2022 - 2026", "details": "CGPA: 7.75 / 10"}],
            "certifications": [{"name": "Python DS", "issuer": "IBM", "date": "Feb 2024", "credential_id": "9F4EATJ53LKM"}],
            "hobbies": ["Yoga"],
            "interests": ["Geopolitics"],
            "template": "modern",
        },
    )
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    parsed_back = client.post(
        "/api/parse",
        files={"resume": ("alex.docx", res.content, res.headers["content-type"])},
    )
    assert parsed_back.status_code == 200
    data = parsed_back.json()
    assert data["name"] == "Alex Student"
    assert data["contact"]["email"] == "alex@example.com"
    assert data["certifications"][0]["credential_id"] == "9F4EATJ53LKM"
    assert "Yoga" in data["interests"]["hobbies"]
