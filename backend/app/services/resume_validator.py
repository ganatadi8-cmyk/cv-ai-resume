from __future__ import annotations

import json
import re
from typing import Any

RESPONSIBILITY_VERBS = ("led", "managed", "executed", "directed", "spearheaded", "oversaw")
NUMBER_TOKEN_RE = re.compile(r"\d+(?:\.\d+)?%?")
URL_CHECK_RE = re.compile(r"https?://[^\s<>()\"']+", re.IGNORECASE)


def _digits_only(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def _extract_numbers(value: Any) -> list[str]:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return NUMBER_TOKEN_RE.findall(text)


def _extract_urls(value: Any) -> set[str]:
    text = json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value
    return {m.group(0).rstrip(".,;)\"'").lower() for m in URL_CHECK_RE.finditer(text)}


def detect_inflated_verbs(original_text: str, improved_text: str) -> list[str]:
    """Flag responsibility-raising verbs introduced in improved text that were absent in original."""
    orig_lower = original_text or ""
    imp_lower = improved_text or ""
    flagged: list[str] = []
    for verb in RESPONSIBILITY_VERBS:
        pattern = re.compile(rf"\b{re.escape(verb)}\b", re.IGNORECASE)
        if pattern.search(imp_lower) and not pattern.search(orig_lower):
            flagged.append(verb.capitalize())
    return flagged


def validate_parsed_resume(
    parsed: dict[str, Any],
    baseline: dict[str, Any],
    raw_source: str,
) -> list[str]:
    """Validate LLM-parsed structured data against the raw source and deterministic baseline."""
    errors: list[str] = []
    norm_source = re.sub(r"\s+", " ", raw_source.lower())

    for sec in ("education", "experience", "projects", "certifications"):
        exp_count = len(baseline.get(sec) or [])
        got_count = len(parsed.get(sec) or [])
        if exp_count and got_count != exp_count:
            errors.append(
                f"Section '{sec}' count mismatch: expected {exp_count}, got {got_count}."
            )

    base_contact = baseline.get("contact") or {}
    parsed_contact = parsed.get("contact") or {}
    if base_contact.get("email") and (parsed_contact.get("email") or "").lower() != base_contact["email"].lower():
        errors.append(
            f"Contact email mismatch: expected '{base_contact['email']}'."
        )
    if base_contact.get("phone") and _digits_only(parsed_contact.get("phone") or "") != _digits_only(base_contact["phone"]):
        errors.append("Contact phone digits were altered or dropped.")

    for idx, cert in enumerate(baseline.get("certifications") or []):
        cid = (cert.get("credential_id") or "").strip()
        if cid:
            parsed_certs = parsed.get("certifications") or []
            if idx >= len(parsed_certs) or (parsed_certs[idx].get("credential_id") or "").strip() != cid:
                errors.append(f"Certification credential ID '{cid}' was missing or altered.")

    parsed_urls = _extract_urls(parsed)
    for url in _extract_urls(baseline):
        if url not in parsed_urls:
            errors.append(f"Link '{url}' from source was missing in parsed output.")

    skills_obj = parsed.get("skills") or {}
    all_skills = list(skills_obj.get("all") or [])
    for cat_items in (skills_obj.get("categories") or {}).values():
        for item in cat_items or []:
            if item not in all_skills:
                all_skills.append(item)

    for skill in all_skills:
        if skill and skill.lower() not in norm_source:
            errors.append(f"Skill '{skill}' does not exist in the original resume text.")

    return errors


def validate_improved_resume(
    original: dict[str, Any],
    improved: dict[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    """Validate LLM-improved resume JSON strictly preserves facts, numbers, dates, and skills."""
    errors: list[str] = []
    conflicts: list[dict[str, Any]] = []
    source_blob = json.dumps(original, ensure_ascii=False).lower()

    for sec in ("education", "experience", "projects", "certifications", "additional_sections"):
        orig_items = original.get(sec) or []
        imp_items = improved.get(sec) or []
        if len(imp_items) != len(orig_items):
            errors.append(
                f"Section '{sec}' entry count changed from {len(orig_items)} to {len(imp_items)}."
            )

    # Preserve contact identifiers cleanly
    orig_c = original.get("contact") or {}
    imp_c = improved.get("contact") or {}
    for field in ("email", "linkedin", "github", "portfolio"):
        if (orig_c.get(field) or "").strip() and (imp_c.get(field) or "").strip() != (orig_c.get(field) or "").strip():
            errors.append(f"Contact field '{field}' was modified.")
    if orig_c.get("phone") and _digits_only(imp_c.get("phone") or "") != _digits_only(orig_c["phone"]):
        errors.append("Contact phone number was modified.")

    # Verify links preserved
    orig_urls = _extract_urls(original)
    imp_urls = _extract_urls(improved)
    if not orig_urls.issubset(imp_urls):
        errors.append("One or more source URLs were removed or altered.")

    # Education dates & scores unchanged
    for idx, orig_edu in enumerate(original.get("education") or []):
        if idx < len(improved.get("education") or []):
            imp_edu = improved["education"][idx]
            for fld in ("institution", "start", "end", "score"):
                if (orig_edu.get(fld) or "").strip() != (imp_edu.get(fld) or "").strip():
                    errors.append(f"Education[{idx}].{fld} was modified.")

    # Certifications credential IDs & dates unchanged
    for idx, orig_cert in enumerate(original.get("certifications") or []):
        if idx < len(improved.get("certifications") or []):
            imp_cert = improved["certifications"][idx]
            for fld in ("name", "issuer", "date", "credential_id"):
                if (orig_cert.get(fld) or "").strip() != (imp_cert.get(fld) or "").strip():
                    errors.append(f"Certification[{idx}].{fld} was modified.")

    # Experience metadata, numbers, and verb inflation
    for idx, orig_exp in enumerate(original.get("experience") or []):
        if idx >= len(improved.get("experience") or []):
            continue
        imp_exp = improved["experience"][idx]
        for fld in ("company", "role", "location", "start", "end"):
            if (orig_exp.get(fld) or "").strip() != (imp_exp.get(fld) or "").strip():
                errors.append(f"Experience[{idx}].{fld} was modified.")
        orig_bullets = " ".join(orig_exp.get("bullets") or [])
        imp_bullets = " ".join(imp_exp.get("bullets") or [])
        if sorted(_extract_numbers(orig_bullets)) != sorted(_extract_numbers(imp_bullets)):
            errors.append(f"Experience[{idx}] altered or invented numeric metrics.")
        inflated = detect_inflated_verbs(orig_bullets, imp_bullets)
        if inflated:
            conflicts.append(
                {
                    "type": "verb_inflation",
                    "section": "experience",
                    "index": idx,
                    "verbs": inflated,
                    "message": (
                        f"Experience '{orig_exp.get('company')}' introduced higher-responsibility verb(s): {', '.join(inflated)}."
                    ),
                }
            )

    # Projects metadata, numbers, and verb inflation
    for idx, orig_proj in enumerate(original.get("projects") or []):
        if idx >= len(improved.get("projects") or []):
            continue
        imp_proj = improved["projects"][idx]
        for fld in ("title", "year", "type"):
            if (orig_proj.get(fld) or "").strip() != (imp_proj.get(fld) or "").strip():
                errors.append(f"Project[{idx}].{fld} was modified.")
        orig_text = " ".join(orig_proj.get("bullets") or [])
        imp_text = " ".join(imp_proj.get("bullets") or [])
        if sorted(_extract_numbers(orig_text)) != sorted(_extract_numbers(imp_text)):
            errors.append(f"Project[{idx}] altered or invented numeric metrics.")
        inflated = detect_inflated_verbs(orig_text, imp_text)
        if inflated:
            conflicts.append(
                {
                    "type": "verb_inflation",
                    "section": "projects",
                    "index": idx,
                    "verbs": inflated,
                    "message": (
                        f"Project '{orig_proj.get('title')}' introduced higher-responsibility verb(s): {', '.join(inflated)}."
                    ),
                }
            )

    # Summary numbers & verb inflation
    orig_summary = original.get("summary") or ""
    imp_summary = improved.get("summary") or ""
    if sorted(_extract_numbers(orig_summary)) != sorted(_extract_numbers(imp_summary)):
        errors.append("Summary altered or invented numeric values.")
    summary_verbs = detect_inflated_verbs(orig_summary, imp_summary)
    if summary_verbs:
        conflicts.append(
            {
                "type": "verb_inflation",
                "section": "summary",
                "index": 0,
                "verbs": summary_verbs,
                "message": f"Summary introduced higher-responsibility verb(s): {', '.join(summary_verbs)}.",
            }
        )

    # Verify no unbacked skills exist
    imp_skills = (improved.get("skills") or {}).get("all") or []
    for skill in imp_skills:
        if skill and skill.lower() not in source_blob:
            errors.append(f"Skill '{skill}' was added without existing in original resume.")

    return errors, conflicts
