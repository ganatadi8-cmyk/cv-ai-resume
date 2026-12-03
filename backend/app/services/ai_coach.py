import json
import os
import re
import time
from textwrap import shorten
from typing import TypeVar
from urllib.parse import quote

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.logging import logger
from app.schemas.ai import (
    AICoachOutput,
    ResumeProfileInput,
    TailoredExperience,
    TailoredProject,
    TailoredResumeAIOutput,
)
from app.services.skill_extractor import SkillComparison

TModel = TypeVar("TModel", bound=BaseModel)

DEFAULT_GEMINI_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.8-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
    "gemini-2.5-flash",
)
TRANSIENT_GEMINI_STATUSES = {404, 429, 500, 502, 503, 504}

SYSTEM_PROMPT = (
    "You are an expert career coach for college students. "
    "Generate every recommendation, suggestion, interview "
    "question, answer strategy, study plan, summary, and "
    "pitch from the provided resume and job description. "
    "NEVER fabricate experience, roles, dates, metrics, education, or skills "
    "that the candidate has not shown. Every recommendation must "
    "be grounded in the resume text, the job description, the "
    "matched skills, the missing skills, or the score breakdown. "
    "If a skill is missing, frame it as a learning/preparation "
    "gap instead of pretending the candidate has it. Use strong action verbs "
    "and measurable impact framing without inventing fake numbers. "
    "Every sentence must be clean natural language, with no debug text, "
    "schema field names, placeholder brackets, or metadata."
)

STRICT_TAILOR_SYSTEM_PROMPT = (
    "You are a factual ATS resume editor. Your strict rules:\n"
    "1. NEVER fabricate employers, job titles, dates, degrees, certifications, projects, "
    "metrics, percentages, or skills not provided by the user.\n"
    "2. ONLY rewrite, sharpen, and reorder phrasing from what the user provided.\n"
    "3. Start every bullet with a strong action verb and highlight measurable impact when "
    "the user supplied numbers (do NOT invent placeholder brackets like [X%] or fake metrics).\n"
    "4. Incorporate exact keywords from the job description ONLY where truthfully supported by "
    "the user's existing skills, experience, or projects; list unbacked JD keywords as gaps.\n"
    "5. Output valid JSON matching the schema with clean, concise, ATS-ready prose."
)


class AICoachConfigurationError(RuntimeError):
    """Raised when no AI provider is configured."""


class AICoachGenerationError(RuntimeError):
    """Raised when the AI API call fails."""


class AICoachService:
    """Generate coaching feedback and strictly grounded tailored resumes via Gemini or OpenAI."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @staticmethod
    def _gemini_key() -> str:
        return (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("Gemini_API_Key", "").strip()
            or os.getenv("RESUME_ANALYZER", "").strip()
        )

    @staticmethod
    def _openai_key() -> str:
        return os.getenv("OPENAI_API_KEY", "").strip()

    def _require_provider(self) -> tuple[bool, str]:
        gemini_key = self._gemini_key()
        openai_key = self._openai_key()
        if not self.settings.enable_openai and not gemini_key:
            raise AICoachConfigurationError("ENABLE_OPENAI must be true for Phase 6.")
        if not gemini_key and not openai_key:
            raise AICoachConfigurationError(
                "OPENAI_API_KEY is required (or set GEMINI_API_KEY). Phase 6 generates coaching content with AI."
            )
        use_gemini = bool(gemini_key)
        return use_gemini, ("Gemini" if use_gemini else "OpenAI")

    def generate(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
    ) -> AICoachOutput:
        use_gemini, provider_label = self._require_provider()
        prompt = self._build_prompt(resume_text, job_description, skills, score_breakdown)

        try:
            output = self._run_structured(
                use_gemini=use_gemini,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt + self._coach_json_suffix(),
                schema=AICoachOutput,
            )
            issues = self._quality_issues(output)
            if issues:
                retry_prompt = self._build_prompt(
                    resume_text, job_description, skills, score_breakdown, quality_feedback=issues
                )
                output = self._run_structured(
                    use_gemini=use_gemini,
                    system_prompt=SYSTEM_PROMPT,
                    user_prompt=retry_prompt + self._coach_json_suffix(),
                    schema=AICoachOutput,
                )
                if self._quality_issues(output):
                    raise AICoachGenerationError(
                        f"{provider_label} returned malformed or insufficiently grounded coaching content."
                    )
            output.ai_generated = True
            return output
        except Exception as exc:
            self._handle_exception(exc, provider_label)

    def tailor(
        self,
        profile: ResumeProfileInput,
        job_description: str,
        skills: SkillComparison,
    ) -> tuple[TailoredResumeAIOutput, str]:
        use_gemini, provider_label = self._require_provider()
        user_prompt = self._build_tailor_prompt(profile, job_description, skills)

        try:
            output = self._run_structured(
                use_gemini=use_gemini,
                system_prompt=STRICT_TAILOR_SYSTEM_PROMPT,
                user_prompt=user_prompt + self._tailor_json_suffix(),
                schema=TailoredResumeAIOutput,
            )
            issues = self._tailor_quality_issues(output)
            if issues:
                output = self._run_structured(
                    use_gemini=use_gemini,
                    system_prompt=STRICT_TAILOR_SYSTEM_PROMPT,
                    user_prompt=user_prompt
                    + "\nFix these issues strictly: "
                    + "; ".join(issues)
                    + self._tailor_json_suffix(),
                    schema=TailoredResumeAIOutput,
                )
            reconciled = self._reconcile_facts(profile, output, skills)
            provider = getattr(output, "_provider_used", "gemini" if use_gemini else "openai")
            return reconciled, provider
        except Exception as exc:
            self._handle_exception(exc, provider_label)

    def _run_structured(
        self,
        *,
        use_gemini: bool,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> TModel:
        if use_gemini:
            return self._call_gemini_json(system_prompt, user_prompt, schema)
        return self._call_openai_parsed(system_prompt, user_prompt, schema)

    def _call_gemini_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> TModel:
        api_key = self._gemini_key()
        configured_model = os.getenv("GEMINI_MODEL", "").strip()
        models = (configured_model,) if configured_model else DEFAULT_GEMINI_MODELS
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.35},
        }

        last_error: Exception | None = None
        busy_models: list[str] = []
        attempts = list(models)
        retried_busy = False

        idx = 0
        while idx < len(attempts):
            model = attempts[idx]
            idx += 1
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
            try:
                response = httpx.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json=payload,
                    timeout=20.0,
                )
            except httpx.RequestError as exc:
                logger.warning("Gemini transport error on model=%s: %s", model, exc)
                last_error = AICoachGenerationError(
                    "Unable to reach the AI service right now. Please try again."
                )
                continue

            if response.is_success:
                data = response.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                raw_text = "".join(part.get("text", "") for part in parts).strip()
                if not raw_text:
                    raise AICoachGenerationError("AI service returned an empty response.")
                if raw_text.startswith("```"):
                    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text).strip()
                parsed = schema.model_validate_json(raw_text)
                if hasattr(parsed, "ai_provider"):
                    setattr(parsed, "ai_provider", f"gemini:{model}")
                setattr(parsed, "_provider_used", f"gemini:{model}")
                return parsed

            logger.warning("Gemini API error status=%s model=%s", response.status_code, model)
            if response.status_code in {401, 403}:
                raise AICoachGenerationError("Gemini authentication failed. Check your API key.")
            if response.status_code == 503:
                busy_models.append(model)
                last_error = AICoachGenerationError(
                    "Gemini is temporarily experiencing high demand. Please wait a few seconds and try again."
                )
            elif response.status_code == 429:
                last_error = AICoachGenerationError(
                    "Gemini usage quota reached temporarily. Please wait a moment and try again."
                )
            else:
                last_error = AICoachGenerationError("Gemini could not generate a response right now.")

            if response.status_code in TRANSIENT_GEMINI_STATUSES and not configured_model:
                if idx == len(attempts) and busy_models and not retried_busy:
                    retried_busy = True
                    time.sleep(1.5)
                    attempts.append(busy_models[0])
                continue
            if response.status_code == 503 and configured_model and not retried_busy:
                retried_busy = True
                time.sleep(1.5)
                attempts.append(model)
                continue
            raise last_error

        raise last_error or AICoachGenerationError("Gemini coaching generation failed.")

    def _call_openai_parsed(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
    ) -> TModel:
        from openai import OpenAI

        client = OpenAI(api_key=self._openai_key())
        response = client.responses.parse(
            model=self.settings.openai_model,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            text_format=schema,
        )
        parsed = response.output_parsed
        if hasattr(parsed, "ai_provider"):
            setattr(parsed, "ai_provider", f"openai:{self.settings.openai_model}")
        setattr(parsed, "_provider_used", f"openai:{self.settings.openai_model}")
        return parsed

    @staticmethod
    def _handle_exception(exc: Exception, provider_label: str) -> None:
        if isinstance(exc, AICoachGenerationError):
            raise exc
        logger.warning("%s generation error: %s", provider_label, type(exc).__name__)
        error_message = str(exc)
        if "insufficient_quota" in error_message or "exceeded your current quota" in error_message:
            raise AICoachGenerationError(
                f"{provider_label} quota is unavailable for this API key. Check billing/quota or use another key."
            ) from exc
        if "Incorrect API key" in error_message or "invalid_api_key" in error_message:
            raise AICoachGenerationError(
                f"{provider_label} authentication failed. Check OPENAI_API_KEY."
            ) from exc
        raise AICoachGenerationError(f"{provider_label} coaching generation failed.") from exc

    @staticmethod
    def _coach_json_suffix() -> str:
        return (
            "\nReturn ONLY valid JSON matching this exact structure:\n"
            '{"ai_summary":"string","resume_recommendations":["4+ strings"],'
            '"job_alignment_advice":["3+ strings"],'
            '"interview_questions":[{"question":"string","why_it_matters":"string","strong_answer_points":["2+ strings"]}],'
            '"answer_strategy":["4+ strings"],"study_plan":["7 strings"],"recruiter_pitch":"string"}\n'
            "Include at least 5 interview_questions items and at least 7 study_plan items."
        )

    @staticmethod
    def _tailor_json_suffix() -> str:
        return (
            "\nReturn ONLY valid JSON matching this exact structure:\n"
            '{"tailored_summary":"string",'
            '"tailored_experience":[{"role":"exact input role","company":"exact input company","duration":"exact input duration","bullets":["rewritten bullets"]}],'
            '"tailored_projects":[{"name":"exact input name","tech":"exact input tech","bullets":["rewritten bullets"]}],'
            '"matched_keywords":["keywords truthfully present"],'
            '"missing_keywords":["JD keywords absent from user profile"],'
            '"tailoring_notes":["2-4 concise notes explaining how wording was aligned without inventing facts"]}'
        )

    def _build_prompt(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
        quality_feedback: list[str] | None = None,
    ) -> str:
        feedback_text = ""
        if quality_feedback:
            feedback_text = (
                "\nPrevious output quality issues to fix completely:\n- "
                + "\n- ".join(quality_feedback)
                + "\n"
            )

        return f"""
Resume text:
{shorten(resume_text, width=5000, placeholder=" ...")}

Job description:
{shorten(job_description, width=3500, placeholder=" ...")}

Matched skills from deterministic extractor: {skills.matched_skills}
Missing skills from deterministic extractor: {skills.missing_skills}
Score breakdown from deterministic scoring engine: {score_breakdown}
{feedback_text}

Generate all fields in the output schema:
1. A tailored fit summary that separates demonstrated strengths from gaps.
2. At least 4 resume recommendations based on this resume and job description.
   Do not recommend claiming missing skills unless the candidate actually used them.
3. At least 3 job alignment advice items that connect the candidate's shown experience to the JD.
4. At least 5 likely interview questions tailored to the JD and resume, including questions
   about missing skills where the candidate should explain a preparation plan.
5. Why each question matters.
6. Strong answer points grounded in the candidate's shown experience.
7. At least 4 interview answer strategy items.
8. A 7-day study plan based on missing skills and weak score areas.
9. A recruiter pitch the student can say out loud.
"""

    def _build_tailor_prompt(
        self,
        profile: ResumeProfileInput,
        job_description: str,
        skills: SkillComparison,
    ) -> str:
        profile_payload = profile.model_dump(exclude={"template"})
        return (
            "Candidate details (JSON - treat every fact, company, date, degree, skill, and metric as strict truth):\n"
            f"{json.dumps(profile_payload, ensure_ascii=False)}\n\n"
            "Target Job Description:\n"
            f"{shorten(job_description, width=4000, placeholder=' ...')}\n\n"
            f"Matched skills: {skills.matched_skills}\n"
            f"Missing JD skills (DO NOT add these to the candidate's resume): {skills.missing_keywords if hasattr(skills, 'missing_keywords') else skills.missing_skills}\n\n"
            "Rewrite ONLY:\n"
            "- tailored_summary: 2-3 punchy ATS-friendly sentences highlighting truthful strengths relevant to this role.\n"
            "- tailored_experience: Keep the exact same entries, order, roles, companies, and durations; rewrite bullets with strong action verbs, preserved measurable impact (no invented numbers), and natural JD keywords.\n"
            "- tailored_projects: Keep the exact same project names and tech; sharpen bullets with action verbs and impact without inventing features.\n"
        )

    @staticmethod
    def _reconcile_facts(
        profile: ResumeProfileInput,
        ai_output: TailoredResumeAIOutput,
        skills: SkillComparison,
    ) -> TailoredResumeAIOutput:
        """Guarantee roles, companies, durations, and projects cannot be altered or invented."""
        reconciled_exp: list[TailoredExperience] = []
        for idx, src in enumerate(profile.experience):
            rewritten = (
                ai_output.tailored_experience[idx].bullets
                if idx < len(ai_output.tailored_experience) and ai_output.tailored_experience[idx].bullets
                else src.bullets
            )
            reconciled_exp.append(
                TailoredExperience(
                    role=src.role,
                    company=src.company,
                    duration=src.duration,
                    bullets=[b.strip() for b in rewritten if b and b.strip()][:10] or src.bullets,
                )
            )

        reconciled_proj: list[TailoredProject] = []
        for idx, src in enumerate(profile.projects):
            rewritten = (
                ai_output.tailored_projects[idx].bullets
                if idx < len(ai_output.tailored_projects) and ai_output.tailored_projects[idx].bullets
                else src.bullets
            )
            reconciled_proj.append(
                TailoredProject(
                    name=src.name,
                    tech=src.tech,
                    bullets=[b.strip() for b in rewritten if b and b.strip()][:8] or src.bullets,
                )
            )

        return TailoredResumeAIOutput(
            tailored_summary=ai_output.tailored_summary.strip(),
            tailored_experience=reconciled_exp,
            tailored_projects=reconciled_proj,
            matched_keywords=ai_output.matched_keywords or skills.matched_skills,
            missing_keywords=ai_output.missing_keywords or skills.missing_skills,
            tailoring_notes=ai_output.tailoring_notes[:4],
        )

    @staticmethod
    def _tailor_quality_issues(output: TailoredResumeAIOutput) -> list[str]:
        issues: list[str] = []
        placeholder_re = re.compile(r"\[(?:insert|your|x%?|number|metric|date)[^\]]*\]", re.IGNORECASE)
        texts = [output.tailored_summary]
        for exp in output.tailored_experience:
            texts.extend(exp.bullets)
        for proj in output.tailored_projects:
            texts.extend(proj.bullets)
        if any(placeholder_re.search(t) for t in texts):
            issues.append("Remove all bracketed placeholder metrics like [X%] or [insert ...].")
        return issues

    def _quality_issues(self, output: AICoachOutput) -> list[str]:
        issues: list[str] = []
        text_items = [
            output.ai_summary,
            output.recruiter_pitch,
            *output.resume_recommendations,
            *output.job_alignment_advice,
            *output.answer_strategy,
            *output.study_plan,
        ]
        for question in output.interview_questions:
            text_items.extend(
                [
                    question.question,
                    question.why_it_matters,
                    *question.strong_answer_points,
                ]
            )

        bad_patterns = [
            r"\bstrong_answer_points\b",
            r"\binterview_questions\b",
            r"\bIndeterminate\b",
            r"\bN/A\b",
            r"\b\d{4}\s+\d{4}\b",
            r"\b0\.\d{3}\s+0\.\d{3}\b",
            r"\[(?:insert|your|x%?|number|metric)[^\]]*\]",
        ]

        for item in text_items:
            if len(item.strip()) < 12:
                issues.append("One or more generated fields are too short to be useful.")
                break
            if any(re.search(pattern, item, re.IGNORECASE) for pattern in bad_patterns):
                issues.append("Generated text contains schema names, placeholders, or debug artifacts.")
                break

        missing_skill_claims = [
            "currently learning",
            "have experience with aws",
            "have experience with ci/cd",
            "have experience with nlp",
            "my experience with aws",
            "my experience with ci/cd",
            "my experience with nlp",
        ]
        combined_text = " ".join(text_items).lower()
        if any(claim in combined_text for claim in missing_skill_claims):
            issues.append("Generated text overclaims missing skills instead of framing them as gaps.")

        return issues
