import re

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.rate_limit import enforce_ai_rate_limit
from app.database.session import get_db
from app.models import Analysis
from app.schemas import (
    AnalysisResponse,
    AnalysisSummary,
    InterviewKitResponse,
    ResumeProfileInput,
    TailorRequest,
    TailorResponse,
)
from app.services.ai_coach import (
    AICoachConfigurationError,
    AICoachGenerationError,
    AICoachService,
)
from app.services.pdf_exporter import render_resume_pdf
from app.services.resume_parser import ResumeParser
from app.services.scoring_engine import ScoringEngine
from app.services.semantic_matcher import SemanticMatcher
from app.services.skill_extractor import SkillExtractor
from app.services.text_cleaner import TextCleaner

router = APIRouter(prefix="/api", tags=["analysis"])

CLIENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

parser = ResumeParser()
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


def _get_owned_analysis(db: Session, analysis_id: int, client_id: str | None) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None or analysis.client_id != client_id:
        raise HTTPException(status_code=404, detail="Analysis not found.")
    return analysis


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


@router.post("/analyze", response_model=AnalysisResponse)
async def analyze_resume(
    request: Request,
    resume: UploadFile = File(...),
    job_description: str = Form(""),
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> Analysis:
    cleaned_jd = cleaner.clean(job_description)
    if not cleaned_jd:
        raise HTTPException(status_code=400, detail="Job description cannot be empty.")
    if len(cleaned_jd) > get_settings().max_jd_chars:
        raise HTTPException(
            status_code=400,
            detail=f"Job description must be {get_settings().max_jd_chars:,} characters or fewer.",
        )

    resume_text = cleaner.clean(await parser.parse(resume))
    if len(resume_text) < 40:
        raise HTTPException(status_code=400, detail="Resume is too short to analyze.")

    enforce_ai_rate_limit(request, client_id, db)

    skill_comparison = skills.compare(resume_text, cleaned_jd)
    semantic_similarity, embedding = semantic.compare(resume_text, cleaned_jd)
    breakdown = scoring.calculate(resume_text, skill_comparison, semantic_similarity)
    try:
        ai_guidance = coach.generate(
            resume_text=resume_text,
            job_description=cleaned_jd,
            skills=skill_comparison,
            score_breakdown=breakdown,
        )
    except AICoachConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except AICoachGenerationError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    analysis = Analysis(
        client_id=client_id,
        resume_filename=(resume.filename or "resume")[:255],
        resume_text=resume_text,
        job_description=cleaned_jd,
        match_score=round(breakdown["final_score"]),
        semantic_similarity=semantic_similarity,
        matched_skills=skill_comparison.matched_skills,
        missing_skills=skill_comparison.missing_skills,
        suggestions=ai_guidance.resume_recommendations,
        ai_summary=ai_guidance.ai_summary,
        job_alignment_advice=ai_guidance.job_alignment_advice,
        interview_questions=[
            question.model_dump() for question in ai_guidance.interview_questions
        ],
        answer_strategy=ai_guidance.answer_strategy,
        study_plan=ai_guidance.study_plan,
        recruiter_pitch=ai_guidance.recruiter_pitch,
        ai_provider=ai_guidance.ai_provider,
        ai_generated=ai_guidance.ai_generated,
        score_breakdown=breakdown,
        embedding=embedding,
    )
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


@router.post("/parse-resume")
async def parse_uploaded_resume(resume: UploadFile = File(...)) -> dict[str, object]:
    raw_text = await parser.parse(resume)
    cleaned = cleaner.clean(raw_text)
    if len(cleaned) < 20:
        raise HTTPException(status_code=400, detail="Resume file has too little readable text.")

    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", raw_text)
    phone_match = re.search(r"(\+?\d[\d\s\-()]{7,}\d)", raw_text)
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    guessed_name = lines[0][:80] if lines and "@" not in lines[0] and len(lines[0].split()) <= 5 else ""

    return {
        "full_name": guessed_name,
        "email": email_match.group(0) if email_match else "",
        "phone": phone_match.group(0).strip() if phone_match else "",
        "skills": skills.extract(raw_text),
        "raw_text": cleaned[:5000],
    }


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


@router.get("/analyses", response_model=list[AnalysisSummary])
def list_analyses(
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> list[Analysis]:
    query = db.query(Analysis)
    if client_id is None:
        query = query.filter(Analysis.client_id.is_(None))
    else:
        query = query.filter(Analysis.client_id == client_id)
    return query.order_by(Analysis.id.desc()).all()


@router.get("/analyses/{analysis_id}", response_model=AnalysisResponse)
def get_analysis(
    analysis_id: int,
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> Analysis:
    return _get_owned_analysis(db, analysis_id, client_id)


@router.get("/analyses/{analysis_id}/interview-kit", response_model=InterviewKitResponse)
def get_interview_kit(
    analysis_id: int,
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> InterviewKitResponse:
    analysis = _get_owned_analysis(db, analysis_id, client_id)

    return InterviewKitResponse(
        analysis_id=analysis.id,
        ai_summary=analysis.ai_summary,
        interview_questions=analysis.interview_questions,
        answer_strategy=analysis.answer_strategy,
        study_plan=analysis.study_plan,
        recruiter_pitch=analysis.recruiter_pitch,
        ai_provider=analysis.ai_provider,
        ai_generated=analysis.ai_generated,
    )


@router.delete("/analyses/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_analysis(
    analysis_id: int,
    client_id: str | None = Depends(_normalize_client_id),
    db: Session = Depends(get_db),
) -> None:
    analysis = _get_owned_analysis(db, analysis_id, client_id)
    db.delete(analysis)
    db.commit()
