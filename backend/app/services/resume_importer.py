from __future__ import annotations

import io
import re
import zipfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

from app.core.config import get_settings
from app.core.logging import logger

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
V_NS = "urn:schemas-microsoft-com:vml"
W_PREFIX = f"{{{W_NS}}}"
R_ID_ATTR = f"{{{R_NS}}}id"

BULLET_CHARS = ("•", "-", "–", "—", "*", "▪", "◦", "●", "►", "➤", "✓")
LIGATURE_MAP = {
    "\ufb00": "ff",
    "\ufb01": "fi",
    "\ufb02": "fl",
    "\ufb03": "ffi",
    "\ufb04": "ffl",
    "\u00a0": " ",
    "\u200b": "",
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
}

ICON_PREFIX_RE = re.compile(
    r"^(?:(?:phone-alt|phone|envelope|mail-alt|e-mail|email|linkedin-in|linkedin|"
    r"github-alt|github|globe|map-marker-alt|map-marker|location-dot)(?!\.)|"
    r"link(?=\s|[:\-]|$))[\s:-]*",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(
    r"(?:https?://|www\.)[^\s<>()\"'|]+|(?:linkedin\.com|github\.com)/[^\s<>()\"'|]+|"
    r"(?<![@\w.-])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:vercel\.app|netlify\.app|github\.io|pages\.dev|dev|io)(?:/[^\s<>()\"'|]*)?",
    re.IGNORECASE,
)
MONTH_YEAR_RE = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+\d{4}"
)
DATE_RANGE_RE = re.compile(
    rf"(?P<range>(?:{MONTH_YEAR_RE}|\d{{4}})\s*(?:[-–—]+|to)\s*"
    rf"(?:{MONTH_YEAR_RE}|\d{{4}}|Present|Current|Ongoing|Till\s+Date)"
    rf"|{MONTH_YEAR_RE}|\b(?:19|20)\d{{2}}\b)\s*$",
    re.IGNORECASE,
)
SCORE_RE = re.compile(
    r"(?:(?:CGPA|GPA|SGPA|Percentage|Score|Marks|Grade)\s*:?\s*)?"
    r"(?:\d+(?:\.\d+)?\s*/\s*(?:10|4|100)|\d+(?:\.\d+)?%)",
    re.IGNORECASE,
)

SECTION_SYNONYMS: dict[str, set[str]] = {
    "summary": {
        "summary",
        "professional summary",
        "career summary",
        "objective",
        "career objective",
        "profile",
        "about me",
        "personal statement",
        "overview",
    },
    "education": {
        "education",
        "academics",
        "academic background",
        "educational qualifications",
        "qualifications",
        "academic qualifications",
    },
    "experience": {
        "experience",
        "work experience",
        "professional experience",
        "employment",
        "employment history",
        "work history",
        "internships",
        "internship",
        "industrial training",
        "internship experience",
    },
    "projects": {
        "projects",
        "academic projects",
        "key projects",
        "personal projects",
        "research projects",
        "major projects",
    },
    "skills": {
        "skills",
        "technical skills",
        "core competencies",
        "key skills",
        "skills & tools",
        "technical competencies",
        "areas of expertise",
    },
    "certifications": {
        "certifications",
        "certificates",
        "courses",
        "certifications & courses",
        "licenses & certifications",
        "training & certifications",
    },
    "interests": {
        "hobbies & interests",
        "hobbies and interests",
        "hobbies",
        "interests",
        "personal interests",
    },
}

KNOWN_ADDITIONAL_HEADINGS = {
    "achievements",
    "awards",
    "awards & honors",
    "honors",
    "publications",
    "research publications",
    "languages",
    "extra-curricular",
    "extracurricular",
    "extra-curricular activities",
    "extracurricular activities",
    "co-curricular activities",
    "volunteering",
    "volunteer experience",
    "positions of responsibility",
    "leadership",
    "declaration",
    "references",
    "workshops",
    "conferences",
}


@dataclass
class RawLine:
    index: int
    raw_text: str
    text: str
    is_bullet: bool = False
    style: str = ""
    left: str = ""
    right: str = ""
    links: tuple[str, ...] = ()
    source: str = "body"


def _normalize_text(value: str) -> str:
    for src, dst in LIGATURE_MAP.items():
        value = value.replace(src, dst)
    # Strip Private Use Area glyphs (e.g. FontAwesome PDF icons)
    value = re.sub(r"[\uE000-\uF8FF]", "", value)
    return value


def _clean_icon_artifacts(value: str) -> str:
    cleaned = ICON_PREFIX_RE.sub("", value.strip())
    return re.sub(r"[ \t]+", " ", cleaned).strip()


def _split_columns(text: str) -> tuple[str, str]:
    stripped = text.strip()
    if not stripped:
        return "", ""
    if "\t" in stripped:
        parts = [p.strip() for p in re.split(r"\t+", stripped) if p.strip()]
        if len(parts) >= 2:
            return " ".join(parts[:-1]).strip(), parts[-1].strip()
        return (parts[0] if parts else ""), ""
    wide_parts = [p.strip() for p in re.split(r" {3,}", stripped) if p.strip()]
    if len(wide_parts) >= 2:
        return " ".join(wide_parts[:-1]).strip(), wide_parts[-1].strip()
    return stripped, ""


def _split_comma_respecting_parens(text: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
            buf.append(ch)
        elif ch == ")":
            depth = max(0, depth - 1)
            buf.append(ch)
        elif ch == "," and depth == 0:
            candidate = "".join(buf).strip().rstrip(".")
            if candidate:
                items.append(candidate)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip().rstrip(".")
    if tail:
        items.append(tail)
    return items


def _clean_bullet_text(line: str) -> str:
    cleaned = line.strip()
    for ch in BULLET_CHARS:
        if cleaned.startswith(ch):
            cleaned = cleaned[len(ch) :].strip()
            break
    return re.sub(r"\s+", " ", cleaned).strip()


def _starts_with_bullet(text: str) -> bool:
    stripped = text.lstrip()
    return bool(stripped) and stripped[0] in BULLET_CHARS


def _classify_heading(
    line: RawLine, *, allow_generic_allcaps: bool = True
) -> tuple[str | None, str]:
    if line.is_bullet or line.right:
        return None, ""
    raw = re.sub(r"\s+", " ", line.text).strip()
    if not raw or len(raw) > 55:
        return None, ""
    if "@" in raw or "http" in raw.lower() or "www." in raw.lower():
        return None, ""

    candidate = re.sub(r"[:|\-–—]+$", "", raw).strip()
    if not candidate:
        return None, ""
    words = candidate.split()
    if len(words) > 5:
        return None, ""
    norm = re.sub(r"\s+", " ", candidate.lower().replace(" and ", " & "))
    norm_plain = candidate.lower()

    for canonical, synonyms in SECTION_SYNONYMS.items():
        if norm in synonyms or norm_plain in synonyms:
            return canonical, candidate

    if norm in KNOWN_ADDITIONAL_HEADINGS or norm_plain in KNOWN_ADDITIONAL_HEADINGS:
        return "additional", candidate

    # Short ALL-CAPS line without numbers (e.g. PUBLICATIONS, EXTRA-CURRICULAR).
    # Do not apply before the first known section heading so an ALL-CAPS candidate name stays in header.
    letters = [c for c in candidate if c.isalpha()]
    if (
        allow_generic_allcaps
        and letters
        and candidate == candidate.upper()
        and not any(c.isdigit() for c in candidate)
        and len(words) <= 4
        and not candidate.endswith(".")
    ):
        return "additional", candidate

    return None, ""


def _split_date_range(date_text: str) -> tuple[str, str]:
    text = re.sub(r"\s+", " ", date_text).strip(" |()[]")
    if not text:
        return "", ""
    parts = re.split(r"\s*(?:[-–—]+|\bto\b)\s*", text, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return "", text


def _normalize_url(url: str) -> str:
    u = url.strip().rstrip(".,;)")
    if u.lower().startswith(("http://", "https://")):
        return u
    return f"https://{u}"


def _extract_docx_lines(content: bytes) -> list[RawLine]:
    lines: list[RawLine] = []
    idx = 0
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not read DOCX archive.") from exc

    with archive:
        names = archive.namelist()
        xml_targets: list[tuple[str, str, str]] = []

        for header_name in sorted(n for n in names if re.match(r"word/header\d*\.xml$", n)):
            rel_name = header_name.replace("word/", "word/_rels/") + ".rels"
            xml_targets.append((header_name, rel_name, "header"))

        if "word/document.xml" not in names:
            raise HTTPException(status_code=400, detail="Invalid DOCX file: missing document body.")
        xml_targets.append(("word/document.xml", "word/_rels/document.xml.rels", "body"))

        for footer_name in sorted(n for n in names if re.match(r"word/footer\d*\.xml$", n)):
            rel_name = footer_name.replace("word/", "word/_rels/") + ".rels"
            xml_targets.append((footer_name, rel_name, "footer"))

        seen_paragraphs: set[int] = set()

        def read_paragraph(p: ET.Element, rels: dict[str, str], source: str) -> None:
            nonlocal idx
            if id(p) in seen_paragraphs:
                return
            seen_paragraphs.add(id(p))

            pPr = p.find(f"{W_PREFIX}pPr")
            style = ""
            is_bullet = False
            if pPr is not None:
                pStyle = pPr.find(f"{W_PREFIX}pStyle")
                if pStyle is not None:
                    style = pStyle.attrib.get(f"{W_PREFIX}val", "")
                if pPr.find(f"{W_PREFIX}numPr") is not None:
                    is_bullet = True

            parts: list[str] = []
            links: list[str] = []

            def walk(elem: ET.Element) -> None:
                tag = elem.tag.split("}")[-1]
                if tag == "txbxContent":
                    # Nested text boxes are collected separately so inner paragraphs stay distinct.
                    return
                if tag == "hyperlink":
                    rid = elem.attrib.get(R_ID_ATTR, "")
                    target = rels.get(rid, "")
                    if target.startswith(("http://", "https://")) and target not in links:
                        links.append(target)
                if tag == "t" and elem.text:
                    parts.append(elem.text)
                elif tag == "tab":
                    parts.append("\t")
                elif tag in {"br", "cr"}:
                    parts.append("\n")
                for child in elem:
                    walk(child)

            walk(p)
            raw_joined = _normalize_text("".join(parts))
            for subline in raw_joined.splitlines():
                if not subline.strip():
                    continue
                bullet_flag = is_bullet or _starts_with_bullet(subline)
                left, right = _split_columns(subline.strip())
                cleaned = re.sub(r"\s+", " ", subline).strip()
                if bullet_flag:
                    cleaned = _clean_bullet_text(cleaned)
                    left = _clean_bullet_text(left)
                lines.append(
                    RawLine(
                        index=idx,
                        raw_text=subline,
                        text=cleaned,
                        is_bullet=bullet_flag,
                        style=style,
                        left=left,
                        right=right,
                        links=tuple(links),
                        source=source,
                    )
                )
                idx += 1

        for xml_path, rel_path, source in xml_targets:
            rels: dict[str, str] = {}
            if rel_path in names:
                rel_root = ET.fromstring(archive.read(rel_path))
                for rel in rel_root:
                    rid = rel.attrib.get("Id", "")
                    target = rel.attrib.get("Target", "")
                    if rid and target:
                        rels[rid] = target

            root = ET.fromstring(archive.read(xml_path))
            # Document order paragraphs (covers paragraphs inside body, tables, headers/footers)
            for p in root.findall(f".//{W_PREFIX}p"):
                read_paragraph(p, rels, source)
            # Explicit VML / Drawing text boxes
            for txbx in root.findall(f".//{{{V_NS}}}textbox"):
                for p in txbx.findall(f".//{W_PREFIX}p"):
                    read_paragraph(p, rels, source)

    return lines


def _extract_pdf_lines(content: bytes) -> list[RawLine]:
    if not content.lstrip().startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="Could not read PDF resume.")
    try:
        reader = PdfReader(io.BytesIO(content))
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Could not read PDF resume.") from exc

    lines: list[RawLine] = []
    idx = 0
    all_page_uris: list[str] = []

    for page in reader.pages:
        raw_page = _normalize_text(page.extract_text() or "")
        annots = page.get("/Annots") or []
        page_uris: list[str] = []
        for annot in annots:
            try:
                obj = annot.get_object()
                uri = obj.get("/A", {}).get("/URI")
                if isinstance(uri, str) and uri.startswith(("http://", "https://")) and uri not in page_uris:
                    page_uris.append(uri)
            except Exception:
                continue
        all_page_uris.extend(u for u in page_uris if u not in all_page_uris)

        for raw_line in raw_page.splitlines():
            stripped = raw_line.strip()
            if not stripped:
                continue
            bullet_flag = _starts_with_bullet(stripped)
            left, right = _split_columns(stripped)
            cleaned = re.sub(r"\s+", " ", stripped).strip()
            if bullet_flag:
                cleaned = _clean_bullet_text(cleaned)
                left = _clean_bullet_text(left)
            # Match URI annotations whose domain/path appears on this line
            matched_links: list[str] = []
            for uri in page_uris:
                uri_no_scheme = re.sub(r"^https?://", "", uri, flags=re.IGNORECASE).rstrip("/")
                if uri_no_scheme and uri_no_scheme.lower() in cleaned.lower():
                    matched_links.append(uri)
            lines.append(
                RawLine(
                    index=idx,
                    raw_text=raw_line,
                    text=cleaned,
                    is_bullet=bullet_flag,
                    left=left,
                    right=right,
                    links=tuple(matched_links),
                    source="pdf",
                )
            )
            idx += 1

    if not lines:
        raise HTTPException(
            status_code=400,
            detail="No selectable text found in PDF. Upload a text-based PDF or paste resume text.",
        )

    # Preserve any hyperlink annotation missing from extracted text lines
    joined_text = "\n".join(line.text for line in lines).lower()
    for uri in all_page_uris:
        core = re.sub(r"^https?://", "", uri, flags=re.IGNORECASE).rstrip("/").lower()
        if core and core not in joined_text:
            lines.append(
                RawLine(
                    index=idx,
                    raw_text=uri,
                    text=uri,
                    left=uri,
                    links=(uri,),
                    source="pdf_annot",
                )
            )
            idx += 1

    return lines


def _extract_plain_text_lines(text: str) -> list[RawLine]:
    lines: list[RawLine] = []
    idx = 0
    for raw_line in _normalize_text(text).splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        bullet_flag = _starts_with_bullet(stripped)
        left, right = _split_columns(stripped)
        cleaned = re.sub(r"\s+", " ", stripped).strip()
        if bullet_flag:
            cleaned = _clean_bullet_text(cleaned)
            left = _clean_bullet_text(left)
        lines.append(
            RawLine(
                index=idx,
                raw_text=raw_line,
                text=cleaned,
                is_bullet=bullet_flag,
                left=left,
                right=right,
                source="text",
            )
        )
        idx += 1
    return lines


class ResumeImporter:
    """Faithfully parses complete DOCX, PDF, and plain-text resumes into structured JSON."""

    async def import_upload(self, resume: UploadFile) -> dict[str, Any]:
        filename = resume.filename or "resume"
        extension = Path(filename).suffix.lower()
        if extension not in {".docx", ".pdf", ".txt"}:
            raise HTTPException(
                status_code=400,
                detail="Only DOCX, PDF, and TXT resume files are supported.",
            )

        max_bytes = get_settings().max_upload_bytes
        content = await resume.read(max_bytes + 1)
        if not content:
            raise HTTPException(status_code=400, detail="Resume file is empty.")
        if len(content) > max_bytes:
            raise HTTPException(status_code=413, detail="Resume file exceeds the 5 MB limit.")

        if extension == ".docx":
            lines = _extract_docx_lines(content)
        elif extension == ".pdf":
            lines = _extract_pdf_lines(content)
        else:
            lines = _extract_plain_text_lines(content.decode("utf-8", errors="ignore"))

        if not lines:
            raise HTTPException(status_code=400, detail="Resume file has too little readable text.")

        return self.parse_lines(lines)

    def import_text(self, text: str) -> dict[str, Any]:
        lines = _extract_plain_text_lines(text)
        if not lines:
            raise HTTPException(status_code=400, detail="Resume text cannot be empty.")
        return self.parse_lines(lines)

    def parse_lines(self, lines: list[RawLine]) -> dict[str, Any]:
        consumed: set[int] = set()
        header_lines: list[RawLine] = []
        sections: list[tuple[str, str, list[RawLine]]] = []
        current_key: str | None = None
        current_title = ""
        current_items: list[RawLine] = []

        for line in lines:
            if line.source in {"header", "footer"} and current_key is None:
                header_lines.append(line)
                continue

            heading_key, heading_title = _classify_heading(
                line, allow_generic_allcaps=(current_key is not None)
            )
            if heading_key is not None:
                if current_key is not None:
                    sections.append((current_key, current_title, current_items))
                current_key = heading_key
                current_title = heading_title
                current_items = []
                consumed.add(line.index)
                continue

            if current_key is None:
                header_lines.append(line)
            else:
                current_items.append(line)

        if current_key is not None:
            sections.append((current_key, current_title, current_items))

        name, contact = self._parse_header(header_lines, consumed)
        raw_full_text = "\n".join(l.text for l in lines)

        summary_parts: list[str] = []
        education_entries: list[dict[str, str]] = []
        experience_entries: list[dict[str, Any]] = []
        project_entries: list[dict[str, Any]] = []
        skills_data: dict[str, Any] = {"categories": {}, "all": []}
        certifications_entries: list[dict[str, str]] = []
        interests_data: dict[str, list[str]] = {"hobbies": [], "interests": []}
        additional_sections: list[dict[str, Any]] = []
        section_order: list[str] = []

        for sec_key, sec_title, sec_lines in sections:
            if sec_key == "summary":
                if "summary" not in section_order:
                    section_order.append("summary")
                for ln in sec_lines:
                    consumed.add(ln.index)
                    summary_parts.append(ln.text)
            elif sec_key == "education":
                if "education" not in section_order:
                    section_order.append("education")
                education_entries.extend(self._parse_education(sec_lines, consumed))
            elif sec_key == "experience":
                if "experience" not in section_order:
                    section_order.append("experience")
                experience_entries.extend(self._parse_experience(sec_lines, consumed))
            elif sec_key == "projects":
                if "projects" not in section_order:
                    section_order.append("projects")
                project_entries.extend(self._parse_projects(sec_lines, consumed))
            elif sec_key == "skills":
                if "skills" not in section_order:
                    section_order.append("skills")
                parsed_skills = self._parse_skills(sec_lines, consumed)
                for cat, vals in parsed_skills["categories"].items():
                    existing = skills_data["categories"].setdefault(cat, [])
                    for v in vals:
                        if v not in existing:
                            existing.append(v)
                for v in parsed_skills["all"]:
                    if v not in skills_data["all"]:
                        skills_data["all"].append(v)
            elif sec_key == "certifications":
                if "certifications" not in section_order:
                    section_order.append("certifications")
                certifications_entries.extend(self._parse_certifications(sec_lines, consumed))
            elif sec_key == "interests":
                if "interests" not in section_order:
                    section_order.append("interests")
                parsed_int = self._parse_interests(sec_lines, consumed)
                for h in parsed_int["hobbies"]:
                    if h not in interests_data["hobbies"]:
                        interests_data["hobbies"].append(h)
                for it in parsed_int["interests"]:
                    if it not in interests_data["interests"]:
                        interests_data["interests"].append(it)
            elif sec_key == "additional":
                if "additional_sections" not in section_order:
                    section_order.append("additional_sections")
                content_lines = []
                for ln in sec_lines:
                    consumed.add(ln.index)
                    content_lines.append(ln.text)
                if content_lines:
                    additional_sections.append({"heading": sec_title, "content": content_lines})

        # Validate that every parsed skill is genuinely present in the resume source text
        removed_skills = self._validate_skills_against_source(skills_data, raw_full_text)

        # Unmapped text check: ensure no leftover source line is silently discarded
        unmapped_lines = [
            ln for ln in lines if ln.index not in consumed and ln.text.strip()
        ]
        if unmapped_lines:
            additional_sections.append(
                {
                    "heading": "Additional Details",
                    "content": [ln.text for ln in unmapped_lines],
                }
            )
            if "additional_sections" not in section_order:
                section_order.append("additional_sections")

        return {
            "name": name,
            "contact": contact,
            "summary": " ".join(summary_parts).strip(),
            "education": education_entries,
            "experience": experience_entries,
            "projects": project_entries,
            "skills": skills_data,
            "certifications": certifications_entries,
            "interests": interests_data,
            "additional_sections": additional_sections,
            "section_order": section_order,
            "validation": {
                "removed_skills": removed_skills,
                "unmapped_lines_count": len(unmapped_lines),
            },
            "raw_text": raw_full_text,
        }

    def _parse_header(
        self, header_lines: list[RawLine], consumed: set[int]
    ) -> tuple[str, dict[str, Any]]:
        contact: dict[str, Any] = {
            "phone": "",
            "email": "",
            "linkedin": "",
            "github": "",
            "location": "",
            "portfolio": "",
            "headline": "",
            "links": [],
        }
        name = ""
        headline_parts: list[str] = []
        location_candidates: list[str] = []
        role_hint_re = re.compile(
            r"\b(?:developer|engineer|engineering|undergraduate|student|intern|analyst|"
            r"architect|designer|scientist|manager|specialist|fresher|graduate)\b",
            re.IGNORECASE,
        )

        for ln in header_lines:
            consumed.add(ln.index)
            text = _clean_icon_artifacts(ln.text)
            if not text:
                continue

            # Extract embedded hyperlinks first
            for href in ln.links:
                if href.startswith("mailto:") and not contact["email"]:
                    contact["email"] = href.removeprefix("mailto:").strip()
                elif href.startswith(("http://", "https://")):
                    if "linkedin.com" in href.lower():
                        contact["linkedin"] = href
                    elif "github.com" in href.lower():
                        contact["github"] = href
                    elif href not in contact["links"]:
                        contact["links"].append(href)
                        if not contact["portfolio"]:
                            contact["portfolio"] = href

            segments = [s.strip() for s in re.split(r"\s*\|\s*|\s{3,}|\t+", text) if s.strip()]
            for seg in segments:
                seg_clean = _clean_icon_artifacts(seg)
                if not seg_clean:
                    continue

                email_match = EMAIL_RE.search(seg_clean)
                if email_match and not contact["email"]:
                    contact["email"] = email_match.group(0)
                    seg_clean = EMAIL_RE.sub("", seg_clean).strip(" |,-")

                url_matches = list(URL_RE.finditer(seg_clean))
                if url_matches:
                    for m in url_matches:
                        norm_url = _normalize_url(m.group(0))
                        if "linkedin.com" in norm_url.lower():
                            if not contact["linkedin"]:
                                contact["linkedin"] = norm_url
                        elif "github.com" in norm_url.lower():
                            if not contact["github"]:
                                contact["github"] = norm_url
                        elif norm_url not in contact["links"]:
                            contact["links"].append(norm_url)
                            if not contact["portfolio"]:
                                contact["portfolio"] = norm_url
                        seg_clean = seg_clean.replace(m.group(0), "").strip(" |,-")

                # Validate phone digits (8..15 digits, excluding pure year ranges)
                if not contact["phone"] and seg_clean and not re.fullmatch(r"(?:19|20)\d{2}\s*[-–—]\s*(?:19|20)\d{2}", seg_clean):
                    digits_only = re.sub(r"\D", "", seg_clean)
                    if 8 <= len(digits_only) <= 15 and sum(c.isalpha() for c in seg_clean) <= 3:
                        phone_match = re.search(r"\+?\d[\d\s\-()]{6,}\d", seg_clean)
                        if phone_match:
                            contact["phone"] = re.sub(r"\s+", " ", phone_match.group(0)).strip()
                            seg_clean = seg_clean.replace(phone_match.group(0), "").strip(" |,-")

                if not seg_clean:
                    continue

                if not name and not any(c.isdigit() for c in seg_clean) and len(seg_clean.split()) <= 5:
                    name = seg_clean
                elif role_hint_re.search(seg_clean):
                    headline_parts.append(seg_clean)
                else:
                    location_candidates.append(seg_clean)

        if headline_parts:
            contact["headline"] = " | ".join(dict.fromkeys(headline_parts))
        if location_candidates:
            contact["location"] = ", ".join(dict.fromkeys(location_candidates))
        return name, contact

    def _parse_education(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> list[dict[str, str]]:
        entries: list[dict[str, str]] = []
        idx = 0
        degree_hint_re = re.compile(
            r"\b(?:b\.?\s*tech|m\.?\s*tech|b\.?\s*e|m\.?\s*e|b\.?\s*sc|m\.?\s*sc|bachelor|master|"
            r"diploma|intermediate|ssc|secondary|high\s+school|class\s+[xiv]+|phd|mba|bca|mca)\b",
            re.IGNORECASE,
        )

        def extract_left_right(ln: RawLine) -> tuple[str, str]:
            left, right = ln.left or ln.text, ln.right
            if not right:
                score_m = SCORE_RE.search(left)
                date_m = DATE_RANGE_RE.search(left)
                if date_m:
                    right = date_m.group("range").strip()
                    left = left[: date_m.start()].strip(" |-")
                elif score_m and left.endswith(score_m.group(0)):
                    right = score_m.group(0).strip()
                    left = left[: score_m.start()].strip(" |-")
            return left.strip(), right.strip()

        def split_degree_and_score(text: str) -> tuple[str, str]:
            m = SCORE_RE.search(text)
            if not m:
                return text.strip(), ""
            found_score = m.group(0).strip(" ()")
            deg = (text[: m.start()] + " " + text[m.end() :]).strip()
            deg = re.sub(r"\(\s*\)", "", deg)
            deg = re.sub(r"\s*[-–—|]+\s*$", "", deg).strip()
            return re.sub(r"\s+", " ", deg), found_score

        while idx < len(sec_lines):
            ln = sec_lines[idx]
            consumed.add(ln.index)

            # Pipe-delimited single-line format: "Inst | Degree | 2022–2026 | CGPA 7.75/10"
            if "|" in ln.text and not ln.right:
                parts = [p.strip() for p in ln.text.split("|") if p.strip()]
                inst = parts[0] if len(parts) > 0 else ""
                deg = parts[1] if len(parts) > 1 else ""
                start, end, score = "", "", ""
                for p in parts[2:]:
                    if SCORE_RE.search(p):
                        score = p
                    elif DATE_RANGE_RE.search(p):
                        start, end = _split_date_range(p)
                entries.append(
                    {"institution": inst, "degree": deg, "start": start, "end": end, "score": score}
                )
                idx += 1
                continue

            left1, right1 = extract_left_right(ln)
            inst, deg, start, end, score = left1, "", "", "", ""
            if DATE_RANGE_RE.search(right1):
                start, end = _split_date_range(right1)
            elif SCORE_RE.search(right1):
                score = right1

            # Check paired second line (degree + score/date)
            if idx + 1 < len(sec_lines):
                nxt = sec_lines[idx + 1]
                left2, right2 = extract_left_right(nxt)
                nxt_has_score = bool(SCORE_RE.search(right2) or SCORE_RE.search(left2))
                nxt_has_deg = bool(degree_hint_re.search(left2))
                cur_missing_meta = not (start or end) and not score
                should_pair = nxt_has_score or nxt_has_deg or cur_missing_meta or (
                    not DATE_RANGE_RE.search(right2) and not score
                )
                if should_pair:
                    consumed.add(nxt.index)
                    parsed_deg, inline_score = split_degree_and_score(left2)
                    deg = parsed_deg
                    if SCORE_RE.search(right2):
                        score = right2
                    elif inline_score:
                        score = inline_score
                    if DATE_RANGE_RE.search(right2) and not (start or end):
                        start, end = _split_date_range(right2)
                    idx += 2
                else:
                    idx += 1
            else:
                idx += 1

            entries.append(
                {
                    "institution": inst,
                    "degree": deg,
                    "start": start,
                    "end": end,
                    "score": score,
                }
            )
        return entries

    def _parse_experience(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        expect_role_next = False

        for ln in sec_lines:
            consumed.add(ln.index)
            if ln.is_bullet:
                if current is None:
                    current = {
                        "company": "",
                        "role": "",
                        "location": "",
                        "start": "",
                        "end": "",
                        "bullets": [],
                    }
                    entries.append(current)
                current["bullets"].append(ln.text)
                expect_role_next = False
                continue

            if "|" in ln.text:
                parts = [p.strip() for p in ln.text.split("|") if p.strip()]
                start, end = "", ""
                rem: list[str] = []
                for p in parts:
                    if DATE_RANGE_RE.search(p):
                        start, end = _split_date_range(p)
                    else:
                        rem.append(p)
                current = {
                    "company": rem[1] if len(rem) > 1 else (rem[0] if rem else ""),
                    "role": rem[0] if rem else "",
                    "location": rem[2] if len(rem) > 2 else "",
                    "start": start,
                    "end": end,
                    "bullets": [],
                }
                entries.append(current)
                expect_role_next = False
                continue

            left, right = ln.left or ln.text, ln.right
            if not right:
                date_m = DATE_RANGE_RE.search(left)
                if date_m:
                    right = date_m.group("range").strip()
                    left = left[: date_m.start()].strip(" |-")

            if expect_role_next and current is not None and not DATE_RANGE_RE.search(right):
                if not right and "," in left:
                    loc_m = re.search(
                        r"\b(?:Intern|Engineer|Developer|Manager|Analyst|Consultant|Associate|Specialist|Architect|Lead)\s+([A-Z][a-zA-Z.\s]+,\s*[A-Z][a-zA-Z.\s]+)$",
                        left,
                    )
                    if loc_m:
                        right = loc_m.group(1).strip()
                        left = left[: loc_m.start(1)].strip()
                current["role"] = left
                current["location"] = right
                expect_role_next = False
                continue

            # Wrapped bullet continuation lines in PDFs lack leading bullet glyphs
            if current is not None and current["bullets"] and not right:
                current["bullets"][-1] = f"{current['bullets'][-1]} {ln.text}".strip()
                continue

            start, end = _split_date_range(right) if right else ("", "")
            current = {
                "company": left,
                "role": "",
                "location": "",
                "start": start,
                "end": end,
                "bullets": [],
            }
            entries.append(current)
            expect_role_next = True

        return entries

    def _parse_projects(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> list[dict[str, Any]]:
        # Pre-merge project titles split across consecutive non-bullet lines
        merged_lines: list[RawLine] = []
        i = 0
        type_re = re.compile(
            r"(?i)(?:academic|personal|mid[- ]?year|final[- ]?year|capstone|major|minor)\s+project|"
            r"^(?:academic|personal)$"
        )
        meta_prefix_re = re.compile(
            r"(?i)^(?:learning\s+outcomes?|tech\s*stack|technologies|tools|journal\s+link|links?|github)\s*:"
        )

        while i < len(sec_lines):
            cur = sec_lines[i]
            consumed.add(cur.index)
            if (
                not cur.is_bullet
                and not cur.right
                and not DATE_RANGE_RE.search(cur.text)
                and not type_re.search(cur.text)
                and not meta_prefix_re.match(cur.text)
                and i + 1 < len(sec_lines)
            ):
                nxt = sec_lines[i + 1]
                if (
                    not nxt.is_bullet
                    and not type_re.search(nxt.text)
                    and not meta_prefix_re.match(nxt.text)
                    and (nxt.right or DATE_RANGE_RE.search(nxt.text))
                ):
                    consumed.add(nxt.index)
                    combined_left = f"{cur.left or cur.text} {nxt.left or nxt.text}".strip()
                    combined_right = nxt.right
                    if not combined_right:
                        dm = DATE_RANGE_RE.search(combined_left)
                        if dm:
                            combined_right = dm.group("range").strip()
                            combined_left = combined_left[: dm.start()].strip(" |-")
                    merged_lines.append(
                        RawLine(
                            index=cur.index,
                            raw_text=f"{cur.raw_text} {nxt.raw_text}",
                            text=f"{combined_left} {combined_right}".strip(),
                            is_bullet=False,
                            style=cur.style,
                            left=combined_left,
                            right=combined_right,
                            links=tuple(dict.fromkeys([*cur.links, *nxt.links])),
                            source=cur.source,
                        )
                    )
                    i += 2
                    continue
            merged_lines.append(cur)
            i += 1

        projects: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None

        for ln in merged_lines:
            text = ln.text.strip()
            outcome_m = re.match(
                r"(?i)^(?:learning\s+outcomes?|tech\s*stack|technologies|tools)\s*:\s*(.+)$",
                text,
            )
            link_line_m = re.match(r"(?i)^(?:journal\s+link|project\s+link|link|github|url)\s*:\s*(.+)$", text)

            if outcome_m and current is not None:
                items = _split_comma_respecting_parens(outcome_m.group(1))
                for item in items:
                    if item not in current["learning_outcomes"]:
                        current["learning_outcomes"].append(item)
                continue

            if (link_line_m or ln.links) and current is not None:
                found_urls = [_normalize_url(m.group(0)) for m in URL_RE.finditer(text)]
                for url in [*found_urls, *ln.links]:
                    norm = _normalize_url(url)
                    if norm not in current["links"]:
                        current["links"].append(norm)
                if link_line_m:
                    continue

            if ln.is_bullet:
                if current is None:
                    current = {
                        "title": "",
                        "year": "",
                        "type": "",
                        "bullets": [],
                        "learning_outcomes": [],
                        "links": [],
                    }
                    projects.append(current)
                current["bullets"].append(text)
                continue

            if current is not None and not current["type"] and type_re.search(text):
                current["type"] = text
                continue

            left, right = ln.left or text, ln.right
            if not right:
                dm = DATE_RANGE_RE.search(left)
                if dm:
                    right = dm.group("range").strip()
                    left = left[: dm.start()].strip(" |-")

            # Avoid starting a fake project if a plain paragraph appears under an existing project
            if current is not None and not right and len(left.split()) > 14:
                current["bullets"].append(text)
                continue

            current = {
                "title": left,
                "year": right,
                "type": "",
                "bullets": [],
                "learning_outcomes": [],
                "links": [u for u in ln.links],
            }
            projects.append(current)

        return projects

    def _parse_skills(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> dict[str, Any]:
        categories: dict[str, list[str]] = {}
        flat: list[str] = []

        for ln in sec_lines:
            consumed.add(ln.index)
            text = _clean_bullet_text(ln.text)
            if not text:
                continue

            if ":" in text:
                cat, rest = text.split(":", 1)
                category_name = cat.strip()
                items = _split_comma_respecting_parens(rest)
            else:
                category_name = "Technical Skills"
                items = _split_comma_respecting_parens(text)

            target = categories.setdefault(category_name, [])
            for item in items:
                if item and item not in target:
                    target.append(item)
                if item and item not in flat:
                    flat.append(item)

        return {"categories": categories, "all": flat}

    def _parse_certifications(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> list[dict[str, str]]:
        certs: list[dict[str, str]] = []
        cred_re = re.compile(r"(?i)^credential\s*(?:id|no\.?|number)?\s*:?\s*(.+)$")
        idx = 0

        while idx < len(sec_lines):
            ln = sec_lines[idx]
            consumed.add(ln.index)
            left, right = ln.left or ln.text, ln.right
            if not right:
                dm = DATE_RANGE_RE.search(left)
                if dm:
                    right = dm.group("range").strip()
                    left = left[: dm.start()].strip(" |-")

            # Pipe/dash single-line cert fallback
            if "|" in ln.text and not ln.right:
                parts = [p.strip() for p in ln.text.split("|") if p.strip()]
                name = parts[0] if len(parts) > 0 else ""
                issuer, date, cred = "", "", ""
                for p in parts[1:]:
                    cm = cred_re.match(p)
                    if cm:
                        cred = cm.group(1).strip()
                    elif DATE_RANGE_RE.search(p):
                        date = p
                    elif not issuer:
                        issuer = p
                certs.append({"name": name, "issuer": issuer, "date": date, "credential_id": cred})
                idx += 1
                continue

            entry = {"name": left, "issuer": "", "date": right, "credential_id": ""}
            if idx + 1 < len(sec_lines):
                nxt = sec_lines[idx + 1]
                nleft, nright = nxt.left or nxt.text, nxt.right
                cred_inline_re = re.compile(r"(?i)\bCredential\s*(?:ID|No\.?|Number)\s*:?\s*(.+)$")
                cm_inline = cred_inline_re.search(nleft) if not nright else None
                cm = cred_re.match(nright) or cred_re.match(nleft)
                if cm or cm_inline or (nleft and not DATE_RANGE_RE.search(nright) and not DATE_RANGE_RE.search(nleft)):
                    consumed.add(nxt.index)
                    if nright:
                        entry["issuer"] = nleft
                        cm_r = cred_re.match(nright)
                        entry["credential_id"] = cm_r.group(1).strip() if cm_r else nright
                    elif cm_inline:
                        entry["issuer"] = nleft[: cm_inline.start()].strip(" |,-")
                        entry["credential_id"] = cm_inline.group(1).strip()
                    else:
                        cm_l = cred_re.match(nleft)
                        if cm_l:
                            entry["credential_id"] = cm_l.group(1).strip()
                        else:
                            entry["issuer"] = nleft
                    idx += 2
                else:
                    idx += 1
            else:
                idx += 1

            certs.append(entry)

        return certs

    def _parse_interests(
        self, sec_lines: list[RawLine], consumed: set[int]
    ) -> dict[str, list[str]]:
        hobbies: list[str] = []
        interests: list[str] = []

        for ln in sec_lines:
            consumed.add(ln.index)
            text = _clean_bullet_text(ln.text)
            h_m = re.match(r"(?i)^hobbies\s*:\s*(.+)$", text)
            i_m = re.match(r"(?i)^interests\s*:\s*(.+)$", text)
            if h_m:
                hobbies.extend(_split_comma_respecting_parens(h_m.group(1)))
            elif i_m:
                interests.extend(_split_comma_respecting_parens(i_m.group(1)))
            else:
                hobbies.extend(_split_comma_respecting_parens(text))

        return {
            "hobbies": list(dict.fromkeys(h for h in hobbies if h)),
            "interests": list(dict.fromkeys(it for it in interests if it)),
        }

    @staticmethod
    def _validate_skills_against_source(
        skills_data: dict[str, Any], raw_source: str
    ) -> list[str]:
        normalized_source = re.sub(r"\s+", " ", raw_source.lower())
        removed: list[str] = []
        cleaned_categories: dict[str, list[str]] = {}
        cleaned_all: list[str] = []

        for cat, items in skills_data["categories"].items():
            valid_items: list[str] = []
            for skill in items:
                if skill.lower() in normalized_source:
                    valid_items.append(skill)
                    if skill not in cleaned_all:
                        cleaned_all.append(skill)
                else:
                    removed.append(skill)
                    logger.warning("Removed unverified skill '%s' not found in source text.", skill)
            if valid_items:
                cleaned_categories[cat] = valid_items

        skills_data["categories"] = cleaned_categories
        skills_data["all"] = cleaned_all
        return removed
