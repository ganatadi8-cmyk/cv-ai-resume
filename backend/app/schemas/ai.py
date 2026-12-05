from typing import Literal

from pydantic import BaseModel, Field, field_validator


class InterviewQuestion(BaseModel):
    question: str = Field(..., description="Likely interview question.")
    why_it_matters: str = Field(..., description="Why an interviewer may ask this.")
    strong_answer_points: list[str] = Field(
        ...,
        min_length=2,
        description="Bullet points the candidate can use to structure an answer.",
    )


class AICoachOutput(BaseModel):
    ai_summary: str = Field(
        ...,
        description="A tailored fit summary grounded in the resume and job description.",
    )
    resume_recommendations: list[str] = Field(
        ...,
        min_length=4,
        description="Specific resume edits, not generic advice. Mention sections or bullets to improve.",
    )
    job_alignment_advice: list[str] = Field(
        ...,
        min_length=3,
        description="Advice for aligning the candidate with this exact job description.",
    )
    interview_questions: list[InterviewQuestion] = Field(
        ...,
        min_length=5,
        description="Interview questions tailored to the resume, JD, matched skills, and missing skills.",
    )
    answer_strategy: list[str] = Field(
        ...,
        min_length=4,
        description="Practical strategy for answering likely interview questions accurately.",
    )
    study_plan: list[str] = Field(
        ...,
        min_length=7,
        description="A short preparation plan focused on the candidate's gaps and target role.",
    )
    recruiter_pitch: str = Field(
        ...,
        description="A concise pitch the student can say honestly based on shown experience.",
    )
    ai_provider: str = "openai"
    ai_generated: bool = True


class ExperienceInput(BaseModel):
    role: str = Field(..., min_length=1, max_length=120)
    company: str = Field(..., min_length=1, max_length=160)
    location: str = Field(default="", max_length=120)
    duration: str = Field(default="", max_length=80)
    bullets: list[str] = Field(default_factory=list, max_length=15)

    @field_validator("bullets")
    @classmethod
    def clean_bullets(cls, value: list[str]) -> list[str]:
        return [b.strip()[:1000] for b in value if b and b.strip()][:15]


class ProjectInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=240)
    tech: str = Field(default="", max_length=240)
    year: str = Field(default="", max_length=40)
    type: str = Field(default="", max_length=100)
    bullets: list[str] = Field(default_factory=list, max_length=12)
    learning_outcomes: list[str] = Field(default_factory=list, max_length=20)
    links: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("bullets")
    @classmethod
    def clean_bullets(cls, value: list[str]) -> list[str]:
        return [b.strip()[:1000] for b in value if b and b.strip()][:12]


class EducationInput(BaseModel):
    degree: str = Field(..., min_length=1, max_length=160)
    institution: str = Field(..., min_length=1, max_length=160)
    year: str = Field(default="", max_length=60)
    details: str = Field(default="", max_length=200)


class CertificationInput(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    issuer: str = Field(default="", max_length=160)
    date: str = Field(default="", max_length=60)
    credential_id: str = Field(default="", max_length=120)


class AdditionalSectionInput(BaseModel):
    heading: str = Field(..., min_length=1, max_length=80)
    content: list[str] = Field(default_factory=list, max_length=30)


class ResumeProfileInput(BaseModel):
    full_name: str = Field(..., min_length=1, max_length=100)
    headline: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=40)
    location: str = Field(default="", max_length=100)
    links: list[str] = Field(default_factory=list, max_length=8)
    summary: str = Field(default="", max_length=2500)
    skills: list[str] = Field(default_factory=list, max_length=80)
    skill_categories: dict[str, list[str]] = Field(default_factory=dict)
    experience: list[ExperienceInput] = Field(default_factory=list, max_length=15)
    projects: list[ProjectInput] = Field(default_factory=list, max_length=15)
    education: list[EducationInput] = Field(default_factory=list, max_length=8)
    certifications: list[CertificationInput] = Field(default_factory=list, max_length=20)
    hobbies: list[str] = Field(default_factory=list, max_length=25)
    interests: list[str] = Field(default_factory=list, max_length=25)
    additional_sections: list[AdditionalSectionInput] = Field(default_factory=list, max_length=15)
    section_order: list[str] = Field(default_factory=list, max_length=15)
    template: Literal["classic", "modern", "compact"] = "classic"

    @field_validator("skills", "links", "hobbies", "interests")
    @classmethod
    def clean_short_list(cls, value: list[str]) -> list[str]:
        return [item.strip()[:160] for item in value if item and item.strip()]


class TailorRequest(BaseModel):
    profile: ResumeProfileInput
    job_description: str = Field(..., min_length=20, max_length=12000)


class TailoredExperience(BaseModel):
    role: str
    company: str
    duration: str = ""
    bullets: list[str] = Field(default_factory=list)


class TailoredProject(BaseModel):
    name: str
    tech: str = ""
    bullets: list[str] = Field(default_factory=list)


class TailoredResumeAIOutput(BaseModel):
    tailored_summary: str = Field(..., min_length=20)
    tailored_experience: list[TailoredExperience] = Field(default_factory=list)
    tailored_projects: list[TailoredProject] = Field(default_factory=list)
    matched_keywords: list[str] = Field(default_factory=list)
    missing_keywords: list[str] = Field(default_factory=list)
    tailoring_notes: list[str] = Field(default_factory=list)


class TailorResponse(TailoredResumeAIOutput):
    ai_provider: str
    match_score: int
    semantic_similarity: float
    profile: ResumeProfileInput
