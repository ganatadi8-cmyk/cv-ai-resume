import os
import re
import time
from textwrap import shorten
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.schemas.ai import AICoachOutput
from app.services.skill_extractor import SkillComparison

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
    "Do not use generic boilerplate. Do not invent experience "
    "the candidate has not shown. Every recommendation must "
    "be grounded in the resume text, the job description, the "
    "matched skills, the missing skills, or the score breakdown. "
    "If a skill is missing, frame it as a learning/preparation "
    "gap instead of pretending the candidate has it. Do not say "
    "the candidate is currently learning something unless the "
    "resume explicitly says so. Use conditional language such as "
    "'if you have used it' or 'prepare a small project' for skills "
    "that are missing. Do not recommend listing certifications, "
    "coursework, projects, or skills unless the candidate has completed "
    "them. Instead recommend completing a small proof project first. "
    "Every sentence must be clean natural language, with no debug text, "
    "schema field names, random numbers, or metadata. Be specific, "
    "practical, and interview-focused."
)


class AICoachConfigurationError(RuntimeError):
    """Raised when no AI provider is configured."""


class AICoachGenerationError(RuntimeError):
    """Raised when the AI API call fails."""


class AICoachService:
    """Generate all coaching content through Gemini or OpenAI.

    Phase 6 intentionally does not use static interview questions or local
    suggestion templates. The deterministic services still compute facts
    such as matched skills and score breakdown, then the AI generates the
    human-facing guidance from that data.
    """

    def __init__(self) -> None:
        self.settings = get_settings()

    def generate(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
    ) -> AICoachOutput:
        gemini_key = (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("Gemini_API_Key", "").strip()
            or os.getenv("RESUME_ANALYZER", "").strip()
        )
        openai_key = os.getenv("OPENAI_API_KEY", "").strip()
        if not self.settings.enable_openai and not gemini_key:
            raise AICoachConfigurationError("ENABLE_OPENAI must be true for Phase 6.")
        if not gemini_key and not openai_key:
            raise AICoachConfigurationError(
                "OPENAI_API_KEY is required (or set GEMINI_API_KEY). Phase 6 generates coaching content with AI."
            )

        use_gemini = bool(gemini_key)
        provider_label = "Gemini" if use_gemini else "OpenAI"

        try:
            generate_once = self._generate_with_gemini if use_gemini else self._generate_with_openai
            coach_output = generate_once(
                resume_text=resume_text,
                job_description=job_description,
                skills=skills,
                score_breakdown=score_breakdown,
            )
            quality_issues = self._quality_issues(coach_output)
            if quality_issues:
                coach_output = generate_once(
                    resume_text=resume_text,
                    job_description=job_description,
                    skills=skills,
                    score_breakdown=score_breakdown,
                    quality_feedback=quality_issues,
                )
                quality_issues = self._quality_issues(coach_output)
                if quality_issues:
                    raise AICoachGenerationError(
                        f"{provider_label} returned malformed or insufficiently grounded coaching content."
                    )
            return coach_output
        except Exception as exc:
            if isinstance(exc, AICoachGenerationError):
                raise
            error_message = str(exc)
            if "insufficient_quota" in error_message or "exceeded your current quota" in error_message or "429" in error_message:
                raise AICoachGenerationError(
                    f"{provider_label} quota is unavailable for this API key. Check billing/quota or use another key."
                ) from exc
            if "Incorrect API key" in error_message or "invalid_api_key" in error_message or "API_KEY_INVALID" in error_message:
                raise AICoachGenerationError(
                    f"{provider_label} authentication failed. Check your API key."
                ) from exc
            raise AICoachGenerationError(f"{provider_label} coaching generation failed.") from exc

    def _generate_with_gemini(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
        quality_feedback: list[str] | None = None,
    ) -> AICoachOutput:
        api_key = (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("Gemini_API_Key", "").strip()
            or os.getenv("RESUME_ANALYZER", "").strip()
        )
        configured_model = os.getenv("GEMINI_MODEL", "").strip()
        models = (configured_model,) if configured_model else DEFAULT_GEMINI_MODELS
        prompt = (
            self._build_prompt(
                resume_text=resume_text,
                job_description=job_description,
                skills=skills,
                score_breakdown=score_breakdown,
                quality_feedback=quality_feedback,
            )
            + "\nReturn ONLY valid JSON matching this exact structure:\n"
            + '{"ai_summary":"string","resume_recommendations":["4+ strings"],'
            + '"job_alignment_advice":["3+ strings"],'
            + '"interview_questions":[{"question":"string","why_it_matters":"string","strong_answer_points":["2+ strings"]}],'
            + '"answer_strategy":["4+ strings"],"study_plan":["7 strings"],"recruiter_pitch":"string"}\n'
            + "Include at least 5 interview_questions items and at least 7 study_plan items."
        )
        payload = {
            "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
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
                last_error = AICoachGenerationError(f"Gemini request failed: {exc}")
                continue

            if response.is_success:
                data = response.json()
                parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                raw_text = "".join(part.get("text", "") for part in parts).strip()
                if not raw_text:
                    raise AICoachGenerationError("Gemini returned an empty response.")
                if raw_text.startswith("```"):
                    raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text).strip()
                coach_output = AICoachOutput.model_validate_json(raw_text)
                coach_output.ai_provider = f"gemini:{model}"
                coach_output.ai_generated = True
                return coach_output

            if response.status_code == 503:
                busy_models.append(model)
                last_error = AICoachGenerationError(
                    "Gemini is temporarily experiencing high demand. Please wait a few seconds and try again."
                )
            else:
                last_error = AICoachGenerationError(
                    f"Gemini API error ({response.status_code}): {response.text[:200]}"
                )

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

    def _generate_with_openai(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
        quality_feedback: list[str] | None = None,
    ) -> AICoachOutput:
        from openai import OpenAI
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        client = OpenAI(api_key=api_key)
        response = client.responses.parse(
            model=self.settings.openai_model,
            input=[
                {
                    "role": "system",
                    "content": SYSTEM_PROMPT,
                },
                {
                    "role": "user",
                    "content": self._build_prompt(
                        resume_text=resume_text,
                        job_description=job_description,
                        skills=skills,
                        score_breakdown=score_breakdown,
                        quality_feedback=quality_feedback,
                    ),
                },
            ],
            text_format=AICoachOutput,
        )

        coach_output = response.output_parsed
        coach_output.ai_provider = f"openai:{self.settings.openai_model}"
        coach_output.ai_generated = True
        return coach_output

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
2. At least 4 resume recommendations based on this resume and job description. Refer to
   sections such as Skills, Projects, Education, Internship, or Summary when useful.
   Do not recommend adding a missing skill as a skill claim unless the candidate has used it.
3. At least 3 job alignment advice items that connect the candidate's shown experience to the JD.
4. At least 5 likely interview questions tailored to the JD and resume, including questions
   about missing skills where the candidate should explain a learning plan.
5. Why each question matters.
6. Strong answer points grounded in the candidate's shown experience. Do not
   claim AWS, CI/CD, or other missing skills as experience unless the resume shows them.
7. At least 4 interview answer strategy items.
8. A 7-day study plan based on missing skills and weak score areas.
9. A recruiter pitch the student can say out loud.
"""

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
        ]

        for item in text_items:
            if len(item.strip()) < 12:
                issues.append("One or more generated fields are too short to be useful.")
                break
            if any(re.search(pattern, item) for pattern in bad_patterns):
                issues.append("Generated text contains schema names, debug artifacts, or numeric junk.")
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