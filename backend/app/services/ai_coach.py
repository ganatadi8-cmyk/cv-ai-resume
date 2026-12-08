import json
import os
import re
import time
from textwrap import shorten
from typing import Any, TypeVar
from urllib.parse import quote

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.core.logging import logger
from app.schemas.ai import (
    AICoachOutput,
    CoverLetterAIOutput,
    LLMImproveOutput,
    ResumeChangeItem,
    ResumeProfileInput,
    StructuredResumeData,
    TailoredExperience,
    TailoredProject,
    TailoredResumeAIOutput,
)
from app.services.resume_validator import (
    detect_inflated_verbs,
    validate_improved_resume,
    validate_parsed_resume,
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
RETRYABLE_BACKOFF_STATUSES = {429, 500, 502, 503, 504}

PARSE_SYSTEM_PROMPT = (
    "Extract exactly what is in the resume. Do not add, infer, or rewrite. "
    "Use null for missing fields."
)

IMPROVE_SYSTEM_PROMPT = (
    "You are a careful resume editor. You only rewrite existing content. "
    "Never add, remove, or exaggerate facts. Every change needs a reason."
)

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
    """Generate coaching feedback, LLM parsing, and strictly validated resume improvements."""

    def __init__(self) -> None:
        self.settings = get_settings()

    @staticmethod
    def _gemini_key() -> str:
        return (
            os.getenv("GEMINI_API_KEY", "").strip()
            or os.getenv("Gemini_API_Key_3", "").strip()
            or os.getenv("Gemini_API_Key", "").strip()
            or os.getenv("RESUME_ANALYZER", "").strip()
        )

    @staticmethod
    def _openai_key() -> str:
        return os.getenv("OPENAI_API_KEY", "").strip()

    def has_provider_configured(self) -> bool:
        settings = get_settings()
        return bool(self._gemini_key() or (settings.enable_openai and self._openai_key()))

    def _require_provider(self) -> tuple[bool, str]:
        settings = get_settings()
        gemini_key = self._gemini_key()
        openai_key = self._openai_key()
        if not settings.enable_openai and not gemini_key:
            raise AICoachConfigurationError("ENABLE_OPENAI must be true for Phase 6.")
        if not gemini_key and not openai_key:
            raise AICoachConfigurationError(
                "OPENAI_API_KEY is required (or set GEMINI_API_KEY). Phase 6 generates coaching content with AI."
            )
        use_gemini = bool(gemini_key)
        return use_gemini, ("Gemini" if use_gemini else "OpenAI")

    def active_model_name(self, task: str) -> str:
        settings = get_settings()
        if self._gemini_key():
            if task == "parse":
                return os.getenv("GEMINI_MODEL", "").strip() or settings.parse_model
            return os.getenv("GEMINI_MODEL", "").strip() or settings.improve_model
        return settings.openai_parse_model if task == "parse" else settings.openai_improve_model

    def generate(
        self,
        resume_text: str,
        job_description: str,
        skills: SkillComparison,
        score_breakdown: dict[str, float],
    ) -> AICoachOutput:
        use_gemini, provider_label = self._require_provider()
        prompt = self._build_prompt(resume_text, job_description, skills, score_breakdown)
        settings = get_settings()

        try:
            output = self._run_structured(
                use_gemini=use_gemini,
                system_prompt=SYSTEM_PROMPT,
                user_prompt=prompt + self._coach_json_suffix(),
                schema=AICoachOutput,
                temperature=0.35,
                preferred_model=settings.improve_model if use_gemini else settings.openai_model,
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
                    temperature=0.25,
                    preferred_model=settings.improve_model if use_gemini else settings.openai_model,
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
        settings = get_settings()

        try:
            output = self._run_structured(
                use_gemini=use_gemini,
                system_prompt=STRICT_TAILOR_SYSTEM_PROMPT,
                user_prompt=user_prompt + self._tailor_json_suffix(),
                schema=TailoredResumeAIOutput,
                temperature=0.25,
                preferred_model=settings.improve_model if use_gemini else settings.openai_improve_model,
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
                    temperature=0.1,
                    preferred_model=settings.improve_model if use_gemini else settings.openai_improve_model,
                )
            reconciled = self._reconcile_facts(profile, output, skills)
            provider = getattr(output, "_provider_used", "gemini" if use_gemini else "openai")
            return reconciled, provider
        except Exception as exc:
            self._handle_exception(exc, provider_label)

    def parse_resume_with_llm(
        self,
        raw_text: str,
        baseline: dict[str, Any],
    ) -> tuple[dict[str, Any], str, bool, list[str]]:
        """Parse extracted resume text with temperature=0 and programmatic validation + 1 retry + fallback."""
        use_gemini, provider_label = self._require_provider()
        settings = get_settings()
        preferred = settings.parse_model if use_gemini else settings.openai_parse_model

        base_prompt = (
            "Extract all structured data from the following resume text without rewriting or adding anything.\n"
            "Preserve exact wording for summary, bullets, skills, categories, institutions, dates, scores, "
            "credential IDs, certifications, hobbies, interests, links, and any extra headings in additional_sections.\n\n"
            "Resume text:\n"
            f"{raw_text}\n"
            + self._parse_json_suffix()
        )

        validation_errors: list[str] = []
        for attempt in range(2):
            prompt = base_prompt
            if attempt == 1 and validation_errors:
                prompt += (
                    "\nPrevious output failed validation. Fix these exact issues:\n- "
                    + "\n- ".join(validation_errors)
                )
            try:
                parsed_model = self._run_structured(
                    use_gemini=use_gemini,
                    system_prompt=PARSE_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    schema=StructuredResumeData,
                    temperature=0.0,
                    preferred_model=preferred,
                )
                parsed_dict = parsed_model.model_dump()
                validation_errors = validate_parsed_resume(parsed_dict, baseline, raw_text)
                if not validation_errors:
                    merged = {
                        **baseline,
                        **parsed_dict,
                        "section_order": baseline.get("section_order", []),
                        "validation": {
                            "removed_skills": [],
                            "unmapped_lines_count": (baseline.get("validation") or {}).get("unmapped_lines_count", 0),
                        },
                        "raw_text": raw_text,
                    }
                    provider = getattr(parsed_model, "_provider_used", provider_label.lower())
                    return merged, provider, False, []
                logger.warning("LLM parse validation attempt=%s failed count=%s", attempt + 1, len(validation_errors))
            except Exception as exc:
                logger.warning("LLM parse attempt=%s error=%s", attempt + 1, type(exc).__name__)
                validation_errors = [str(exc)]

        return baseline, "deterministic-fallback", True, validation_errors

    def improve_resume_with_llm(
        self,
        original: dict[str, Any],
        job_description: str,
        skills: SkillComparison,
    ) -> dict[str, Any]:
        """Improve resume phrasing with strict invariant checks, 1 retry on failure, and safe fallback."""
        use_gemini, provider_label = self._require_provider()
        settings = get_settings()
        preferred = settings.improve_model if use_gemini else settings.openai_improve_model

        base_prompt = (
            "Today's date is December 2026. Do NOT flag 2024-2026 academic or internship dates as future timeline conflicts.\n\n"
            "Structured resume JSON (every number, date, score, company, role, degree, URL, email, "
            "phone, credential ID, and skill list MUST stay unchanged):\n"
            f"{json.dumps(original, ensure_ascii=False)}\n\n"
            + (
                f"Optional Target Job Description:\n{shorten(job_description, width=5000, placeholder=' ...')}\n\n"
                if job_description
                else "No target job description provided — improve clarity, action verbs, and ATS readability only.\n\n"
            )
            + f"Matched JD skills: {skills.matched_skills}\n"
            + f"Missing JD skills (NEVER add to improved resume): {skills.missing_skills}\n\n"
            + "Editorial task: Actively improve the wording of summary, experience.bullets, and projects.bullets "
            "using stronger action verbs, concise ATS-friendly phrasing, and truthful keyword alignment, and list EVERY rewritten item in `changes` with its `reason`.\n"
            + self._improve_json_suffix()
        )

        has_editable_text = bool(
            (original.get("summary") or "").strip()
            or any(exp.get("bullets") for exp in (original.get("experience") or []))
            or any(proj.get("bullets") for proj in (original.get("projects") or []))
        )

        validation_errors: list[str] = []
        for attempt in range(2):
            prompt = base_prompt
            if attempt == 1 and validation_errors:
                prompt += (
                    "\nPrevious output had issues to fix:\n- "
                    + "\n- ".join(validation_errors)
                )
            try:
                model_out = self._run_structured(
                    use_gemini=use_gemini,
                    system_prompt=IMPROVE_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    schema=LLMImproveOutput,
                    temperature=0.25 if attempt == 0 else 0.35,
                    preferred_model=preferred,
                )
                improved_dict = model_out.improved.model_dump()
                validation_errors, conflicts = validate_improved_resume(original, improved_dict)
                if not validation_errors:
                    changes = self._build_verified_changes(
                        original=original,
                        improved=improved_dict,
                        llm_changes=model_out.changes,
                    )
                    if not changes and has_editable_text and attempt == 0:
                        validation_errors = [
                            "You returned 0 wording edits (`changes` empty). Rewrite at least summary or existing bullet wording to improve action verbs and clarity while keeping all numbers, dates, and facts intact."
                        ]
                        continue
                    for conflict_msg in model_out.conflicts:
                        if not conflict_msg:
                            continue
                        if "future" in conflict_msg.lower() and "2026" in conflict_msg:
                            continue
                        if not any(c["message"] == conflict_msg for c in conflicts):
                            conflicts.append(
                                {
                                    "type": "editor_warning",
                                    "section": "general",
                                    "index": 0,
                                    "verbs": [],
                                    "message": conflict_msg,
                                }
                            )
                    provider = getattr(model_out, "_provider_used", provider_label.lower())
                    return {
                        "improved": improved_dict,
                        "changes": [c.model_dump() for c in changes],
                        "suggestions": model_out.suggestions,
                        "conflicts": conflicts,
                        "ai_provider": provider,
                        "fallback_used": False,
                        "validation_warnings": [],
                    }
                logger.warning("LLM improve validation attempt=%s failed count=%s", attempt + 1, len(validation_errors))
            except Exception as exc:
                logger.warning("LLM improve attempt=%s error=%s", attempt + 1, type(exc).__name__)
                validation_errors = [str(exc)]

        return {
            "improved": original,
            "changes": [],
            "suggestions": ["Verify missing job-description keywords manually if you have hands-on experience with them."],
            "conflicts": [
                {
                    "type": "validation_fallback",
                    "section": "general",
                    "index": 0,
                    "verbs": [],
                    "message": "AI edits were reverted because validation flagged ungrounded or modified facts.",
                }
            ],
            "ai_provider": "fallback-original",
            "fallback_used": True,
            "validation_warnings": validation_errors,
        }

    @staticmethod
    def _build_verified_changes(
        *,
        original: dict[str, Any],
        improved: dict[str, Any],
        llm_changes: list[ResumeChangeItem],
    ) -> list[ResumeChangeItem]:
        reason_by_text: dict[str, str] = {}
        for item in llm_changes:
            if item.improved and item.reason:
                reason_by_text[item.improved.strip()] = item.reason.strip()
            if item.original and item.reason:
                reason_by_text.setdefault(item.original.strip(), item.reason.strip())

        def norm_key(value: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()

        seen_bullet_keys: set[str] = set()
        changes: list[ResumeChangeItem] = []

        def add_change(section: str, index: int, field: str, orig: str, imp: str) -> None:
            o = (orig or "").strip()
            i = (imp or "").strip()
            if not o or not i or o == i:
                return
            imp_key = norm_key(i)
            orig_key = norm_key(o)
            if section in {"experience", "projects"} and imp_key:
                # Skip rewritten bullets that duplicate another existing or already-accepted bullet
                if imp_key != orig_key and imp_key in seen_bullet_keys:
                    return
                seen_bullet_keys.add(imp_key)
            verbs = detect_inflated_verbs(o, i)
            reason = reason_by_text.get(i) or reason_by_text.get(o) or "Improved clarity and ATS phrasing while preserving source facts."
            changes.append(
                ResumeChangeItem(
                    id=f"{section}-{index}-{field}-{len(changes)}",
                    section=section,
                    index=index,
                    field=field,
                    original=o,
                    improved=i,
                    reason=reason,
                    flagged_verbs=verbs,
                )
            )

        for exp in original.get("experience") or []:
            for b in exp.get("bullets") or []:
                k = norm_key(b)
                if k:
                    seen_bullet_keys.add(k)
        for proj in original.get("projects") or []:
            for b in proj.get("bullets") or []:
                k = norm_key(b)
                if k:
                    seen_bullet_keys.add(k)

        add_change("summary", 0, "summary", original.get("summary", ""), improved.get("summary", ""))

        for idx, orig_exp in enumerate(original.get("experience") or []):
            if idx >= len(improved.get("experience") or []):
                continue
            imp_bullets = improved["experience"][idx].get("bullets") or []
            for b_idx, orig_b in enumerate(orig_exp.get("bullets") or []):
                if b_idx < len(imp_bullets):
                    add_change("experience", idx, f"bullet_{b_idx}", orig_b, imp_bullets[b_idx])

        for idx, orig_proj in enumerate(original.get("projects") or []):
            if idx >= len(improved.get("projects") or []):
                continue
            imp_bullets = improved["projects"][idx].get("bullets") or []
            for b_idx, orig_b in enumerate(orig_proj.get("bullets") or []):
                if b_idx < len(imp_bullets):
                    add_change("projects", idx, f"bullet_{b_idx}", orig_b, imp_bullets[b_idx])

        return changes

    def _run_structured(
        self,
        *,
        use_gemini: bool,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        temperature: float = 0.3,
        preferred_model: str | None = None,
    ) -> TModel:
        if use_gemini:
            return self._call_gemini_json(
                system_prompt,
                user_prompt,
                schema,
                temperature=temperature,
                preferred_model=preferred_model,
            )
        return self._call_openai_parsed(
            system_prompt,
            user_prompt,
            schema,
            temperature=temperature,
            preferred_model=preferred_model,
        )

    def _call_gemini_json(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        *,
        temperature: float = 0.3,
        preferred_model: str | None = None,
    ) -> TModel:
        api_key = self._gemini_key()
        configured_model = os.getenv("GEMINI_MODEL", "").strip()
        if configured_model:
            models = [configured_model]
        elif preferred_model:
            models = [preferred_model] + [m for m in DEFAULT_GEMINI_MODELS if m != preferred_model]
        else:
            models = list(DEFAULT_GEMINI_MODELS)

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
        }

        last_error: Exception | None = None
        backoff_count = 0

        for idx, model in enumerate(models):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent"
            try:
                response = httpx.post(
                    url,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    json=payload,
                    timeout=25.0,
                )
            except httpx.RequestError as exc:
                logger.warning("Gemini transport error on model=%s: %s", model, type(exc).__name__)
                last_error = AICoachGenerationError(
                    "Unable to reach the AI service right now. Please try again."
                )
                if backoff_count < 2:
                    time.sleep(0.5 * (2 ** backoff_count))
                    backoff_count += 1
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
                last_error = AICoachGenerationError(
                    "Gemini is temporarily experiencing high demand. Please wait a few seconds and try again."
                )
            elif response.status_code == 429:
                last_error = AICoachGenerationError(
                    "Gemini usage quota reached temporarily. Please wait a moment and try again."
                )
            else:
                last_error = AICoachGenerationError("Gemini could not generate a response right now.")

            if response.status_code in TRANSIENT_GEMINI_STATUSES and (not configured_model or backoff_count < 2):
                if response.status_code in RETRYABLE_BACKOFF_STATUSES and backoff_count < 2:
                    time.sleep(0.5 * (2 ** backoff_count))
                    backoff_count += 1
                if idx + 1 < len(models):
                    continue
                # One final retry on the same configured model after backoff
                if configured_model and backoff_count <= 2:
                    try:
                        retry_resp = httpx.post(
                            url,
                            headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                            json=payload,
                            timeout=25.0,
                        )
                        if retry_resp.is_success:
                            data = retry_resp.json()
                            parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                            raw_text = "".join(part.get("text", "") for part in parts).strip()
                            if raw_text.startswith("```"):
                                raw_text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_text).strip()
                            parsed = schema.model_validate_json(raw_text)
                            if hasattr(parsed, "ai_provider"):
                                setattr(parsed, "ai_provider", f"gemini:{model}")
                            setattr(parsed, "_provider_used", f"gemini:{model}")
                            return parsed
                    except httpx.RequestError:
                        pass
            raise last_error

        raise last_error or AICoachGenerationError("Gemini coaching generation failed.")

    def _call_openai_parsed(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        *,
        temperature: float = 0.2,
        preferred_model: str | None = None,
    ) -> TModel:
        from openai import OpenAI

        model_name = preferred_model or get_settings().openai_model
        client = OpenAI(api_key=self._openai_key(), timeout=25.0, max_retries=1)
        response = client.responses.parse(
            model=model_name,
            temperature=temperature,
            input=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            text_format=schema,
        )
        parsed = response.output_parsed
        if hasattr(parsed, "ai_provider"):
            setattr(parsed, "ai_provider", f"openai:{model_name}")
        setattr(parsed, "_provider_used", f"openai:{model_name}")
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
    def _parse_json_suffix() -> str:
        return (
            "\nReturn ONLY valid JSON matching this exact schema (use null or empty list for missing fields):\n"
            '{"name":"","contact":{"phone":"","email":"","linkedin":"","github":"","location":"","portfolio":"","links":[]},'
            '"summary":"","education":[{"institution":"","degree":"","start":"","end":"","score":""}],'
            '"experience":[{"company":"","role":"","location":"","start":"","end":"","bullets":[]}],'
            '"projects":[{"title":"","year":"","type":"","bullets":[],"learning_outcomes":[],"links":[]}],'
            '"skills":{"categories":{},"all":[]},'
            '"certifications":[{"name":"","issuer":"","date":"","credential_id":""}],'
            '"interests":{"hobbies":[],"interests":[]},'
            '"additional_sections":[{"heading":"","content":[]}]}'
        )

    @staticmethod
    def _improve_json_suffix() -> str:
        return (
            "\nReturn ONLY valid JSON matching this exact structure:\n"
            '{"improved":<same StructuredResumeData schema keeping all numbers, dates, companies, roles, '
            'institutions, scores, emails, phones, URLs, credential_ids, and skills unchanged>,'
            '"changes":[{"id":"string","section":"summary|experience|projects","index":0,"field":"string",'
            '"original":"exact old text","improved":"rewritten text","reason":"why this improves clarity/ATS",'
            '"flagged_verbs":[]}],'
            '"suggestions":["actionable non-fabricated advice"],'
            '"conflicts":["any gaps or responsibility concerns"]}'
        )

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
            f"Missing JD skills (DO NOT add these to the candidate's resume): {skills.missing_skills}\n\n"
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

    def generate_cover_letter(
        self,
        *,
        profile: ResumeProfileInput,
        job_description: str,
        company_name: str = "",
        role_title: str = "",
        tone: str = "professional",
        skills: SkillComparison | None = None,
    ) -> tuple[CoverLetterAIOutput, str, list[str]]:
        """Generate a strict truth-first cover letter grounded exclusively in the user's resume."""
        use_gemini, provider_label = self._require_provider()
        settings = get_settings()
        preferred = settings.improve_model if use_gemini else settings.openai_improve_model

        profile_json = json.dumps(profile.model_dump(exclude={"template"}), ensure_ascii=False)
        target_company = company_name.strip() or "the hiring team"
        target_role = role_title.strip() or "the open role"
        missing_note = (
            f"Skills NOT on candidate resume (NEVER claim experience with these): {skills.missing_skills}\n"
            if skills and skills.missing_skills
            else ""
        )
        prompt = (
            f"Candidate resume data (STRICT SOURCE OF TRUTH):\n{profile_json}\n\n"
            f"Target Company: {target_company}\n"
            f"Target Role: {target_role}\n"
            f"Requested Tone: {tone}\n"
            f"Job Description:\n{shorten(job_description, width=4000, placeholder=' ...')}\n\n"
            f"{missing_note}"
            "Write a clear, tailored 3-paragraph cover letter:\n"
            "- Only reference real companies, roles, projects, education, skills, and numbers present in Candidate resume data.\n"
            "- Never invent years of experience, metrics, employers, degrees, or unbacked skills.\n"
            "- Return ONLY JSON: {\"cover_letter\": \"string\", \"used_facts\": [\"fact 1\", ...]}"
        )
        try:
            output = self._run_structured(
                use_gemini=use_gemini,
                system_prompt=STRICT_TAILOR_SYSTEM_PROMPT,
                user_prompt=prompt,
                schema=CoverLetterAIOutput,
                temperature=0.25,
                preferred_model=preferred,
            )
        except Exception as exc:
            self._handle_exception(exc, provider_label)
            raise

        warnings: list[str] = []
        source_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", profile_json + " " + job_description))
        letter_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", output.cover_letter))
        unbacked_numbers = sorted(letter_numbers - source_numbers)
        if unbacked_numbers:
            warnings.append(
                f"Review numbers in generated letter ({', '.join(unbacked_numbers[:5])}) to verify accuracy."
            )
        if skills:
            lower_letter = output.cover_letter.lower()
            for gap in skills.missing_skills:
                if re.search(rf"(?<![a-z0-9]){re.escape(gap.lower())}(?![a-z0-9])", lower_letter):
                    warnings.append(f"Letter mentions missing JD skill '{gap}'; confirm before sending.")
        provider = getattr(output, "_provider_used", provider_label.lower())
        return output, provider, warnings
