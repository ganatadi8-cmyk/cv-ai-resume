import json
import re

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.ai_cache import get_cached_json, make_cache_key, set_cached_json
from app.core.config import get_settings
from app.core.rate_limit import enforce_ai_rate_limit
from app.database.session import get_db
from app.schemas import (
    ATSScoreSummary,
    ImproveRequest,
    ImproveResponse,
    ResumeProfileInput,
    StructuredResumeData,
    TailorRequest,
    TailorResponse,
)
from app.services.ai_coach import (
    AICoachConfigurationError,
    AICoachGenerationError,
    AICoachService,
)
from app.services.docx_exporter import render_resume_docx
from app.services.pdf_exporter import render_resume_pdf
from app.services.resume_importer import ResumeImporter
from app.services.scoring_engine import ScoringEngine
from app.services.semantic_matcher import SemanticMatcher
from app.services.skill_extractor import SkillExtractor
from app.services.text_cleaner import TextCleaner

router = APIRouter(prefix="/api", tags=["builder"])

CLIENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

importer = ResumeImporter()
cleaner = TextCleaner()
skills = SkillExtractor()
semantic = SemanticMatcher()
scoring = ScoringEngine()
coach = AICoachService()


def _normalize_client_id(
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
) -> str | None:
    if x_client_id is None:
        return None
    cleaned = x_client_id.strip()
    if not cleaned:
        return None
    if not CLIENT_ID_PATTERN.match(cleaned):
        raise HTTPException(status_code=400, detail="Invalid client session identifier.")
    return cleaned


def _profile_to_text(profile: ResumeProfileInput) -> str:
    parts: list[str] = [
        profile.full_name,
        profile.headline,
        profile.email,
        profile.summary,
        "Skills: " + ", ".join(profile.skills) if profile.skills else "",
    ]
    if profile.experience:
        parts.append("Experience")
        for exp in profile.experience:
            parts.append(f"{exp.role} {exp.company} {exp.duration} " + " ".join(exp.bullets))
    if profile.projects:
        parts.append("Projects")
        for proj in profile.projects:
            parts.append(f"{proj.name} {proj.tech} " + " ".join(proj.bullets))
    if profile.education:
        parts.append("Education")
        for edu in profile.education:
            parts.append(f"{edu.degree} {edu.institution} {edu.year} {edu.details}")
    return cleaner.clean(" ".join(p for p in parts if p))


def _structured_to_text(resume: StructuredResumeData) -> str:
    parts: list[str] = [
        resume.name,
        resume.contact.email,
        resume.contact.location,
        resume.summary,
        "Skills: " + ", ".join(resume.skills.all) if resume.skills.all else "",
    ]
    for exp in resume.experience:
        parts.append(f"Experience {exp.company} {exp.role} {exp.start} {exp.end} " + " ".join(exp.bullets))
    for proj in resume.projects:
        parts.append(
            f"Projects {proj.title} {proj.year} {proj.type} "
            + " ".join(proj.bullets)
            + " "
            + " ".join(proj.learning_outcomes)
        )
    for edu in resume.education:
        parts.append(f"Education {edu.institution} {edu.degree} {edu.start} {edu.end} {edu.score}")
    for cert in resume.certifications:
        parts.append(f"{cert.name} {cert.issuer} {cert.date} {cert.credential_id}")
    return cleaner.clean(" ".join(p for p in parts if p))


@router.post("/parse")
@router.post("/parse-resume")
async def parse_resume_endpoint(
    request: Request,
    resume: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    if resume is not None:
        baseline = await importer.import_upload(resume)
    else:
        raw_text = text
        if raw_text is None:
            content_type = request.headers.get("content-type", "")
            if "application/json" in content_type:
                body = await request.json()
                if isinstance(body, dict):
                    raw_text = body.get("raw_text") or body.get("text")
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise HTTPException(
                status_code=400,
                detail="Upload a .docx, .pdf, or .txt resume file, or paste resume text.",
            )
        baseline = importer.import_text(raw_text)

    extracted_text = str(baseline.get("raw_text") or "")
    max_chars = get_settings().max_resume_chars
    if len(extracted_text) > max_chars:
        raise HTTPException(
            status_code=413,
            detail=f"Extracted resume text exceeds the {max_chars:,} character limit.",
        )

    if not coach.has_provider_configured():
        return {
            **baseline,
            "ai_provider": "deterministic-parser",
            "cache_hit": False,
            "fallback_used": True,
            "validation_warnings": ["No AI API key configured; returned deterministic extraction."],
        }

    cache_key = make_cache_key(
        "parse_v2",
        {"model": coach.active_model_name("parse"), "text": extracted_text},
    )
    cached = get_cached_json(db, cache_key)
    if cached is not None:
        return {**cached, "cache_hit": True}

    enforce_ai_rate_limit(request, client_id, db)

    parsed_data, provider, fallback_used, warnings = coach.parse_resume_with_llm(
        extracted_text, baseline
    )
    response_payload = {
        **parsed_data,
        "ai_provider": provider,
        "cache_hit": False,
        "fallback_used": fallback_used,
        "validation_warnings": warnings,
    }
    if not fallback_used:
        set_cached_json(db, cache_key, "parse", response_payload)
    return response_payload


@router.post("/improve", response_model=ImproveResponse)
def improve_resume_endpoint(
    request: Request,
    payload: ImproveRequest,
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> ImproveResponse:
    original_dict = payload.resume.model_dump()
    if len(json.dumps(original_dict, ensure_ascii=False)) > get_settings().max_resume_chars * 2:
        raise HTTPException(status_code=413, detail="Resume payload exceeds maximum allowed size.")

    cleaned_jd = cleaner.clean(payload.job_description)
    if len(cleaned_jd) > get_settings().max_jd_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Job description must be {get_settings().max_jd_chars:,} characters or fewer.",
        )

    resume_text = _structured_to_text(payload.resume)
    if len(resume_text) < 20:
        raise HTTPException(
            status_code=400,
            detail="Add resume details before running AI improvement.",
        )

    skill_comparison = skills.compare(resume_text, cleaned_jd) if cleaned_jd else skills.compare(resume_text, resume_text)
    semantic_sim, _ = semantic.compare(resume_text, cleaned_jd or resume_text)
    breakdown = scoring.calculate(resume_text, skill_comparison, semantic_sim)
    ats_summary = ATSScoreSummary(
        score=round(breakdown["final_score"]),
        matched_keywords=skill_comparison.matched_skills,
        missing_keywords=skill_comparison.missing_skills if cleaned_jd else [],
        breakdown=breakdown,
    )

    cache_key = make_cache_key(
        "improve_v2",
        {
            "model": coach.active_model_name("improve"),
            "resume": original_dict,
            "jd": cleaned_jd,
        },
    )
    cached = get_cached_json(db, cache_key)
    if cached is not None:
        return ImproveResponse(**{**cached, "cache_hit": True})

    enforce_ai_rate_limit(request, client_id, db)

    if not coach.has_provider_configured():
        raise HTTPException(
            status_code=503,
            detail="OPENAI_API_KEY is required (or set GEMINI_API_KEY) for AI resume improvement.",
        )

    result = coach.improve_resume_with_llm(original_dict, cleaned_jd, skill_comparison)
    response_obj = ImproveResponse(
        improved=StructuredResumeData(**result["improved"]),
        changes=result["changes"],
        suggestions=result["suggestions"],
        conflicts=result["conflicts"],
        ats_score=ats_summary,
        ai_provider=result["ai_provider"],
        cache_hit=False,
        fallback_used=result["fallback_used"],
        validation_warnings=result["validation_warnings"],
    )
    if not result["fallback_used"]:
        set_cached_json(db, cache_key, "improve", response_obj.model_dump())
    return response_obj


@router.post("/tailor", response_model=TailorResponse)
def tailor_resume(
    request: Request,
    payload: TailorRequest,
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> TailorResponse:
    cleaned_jd = cleaner.clean(payload.job_description)
    if len(cleaned_jd) < 20:
        raise HTTPException(status_code=400, detail="Job description must be at least 20 characters.")

    profile_text = _profile_to_text(payload.profile)
    if len(profile_text) < 30:
        raise HTTPException(
            status_code=400,
            detail="Add your summary, skills, experience, or projects before tailoring.",
        )

    enforce_ai_rate_limit(request, client_id, db)

    skill_comparison = skills.compare(profile_text, cleaned_jd)
    semantic_similarity, _ = semantic.compare(profile_text, cleaned_jd)
    breakdown = scoring.calculate(profile_text, skill_comparison, semantic_similarity)

    try:
        tailored, provider = coach.tailor(
            profile=payload.profile,
            job_description=cleaned_jd,
            skills=skill_comparison,
        )
    except AICoachConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AICoachGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    return TailorResponse(
        tailored_summary=tailored.tailored_summary,
        tailored_experience=tailored.tailored_experience,
        tailored_projects=tailored.tailored_projects,
        matched_keywords=tailored.matched_keywords,
        missing_keywords=tailored.missing_keywords,
        tailoring_notes=tailored.tailoring_notes,
        ai_provider=provider,
        match_score=round(breakdown["final_score"]),
        semantic_similarity=semantic_similarity,
        profile=payload.profile,
    )


@router.post("/export-pdf")
def export_resume_pdf(profile: ResumeProfileInput) -> Response:
    pdf_bytes = render_resume_pdf(profile)
    slug = re.sub(r"[^a-z0-9]+", "-", profile.full_name.lower()).strip("-") or "resume"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-resume.pdf"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/export-docx")
def export_resume_docx(profile: ResumeProfileInput) -> Response:
    docx_bytes = render_resume_docx(profile)
    slug = re.sub(r"[^a-z0-9]+", "-", profile.full_name.lower()).strip("-") or "resume"
    return Response(
        content=docx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-resume.docx"',
            "Cache-Control": "no-store",
        },
    )
