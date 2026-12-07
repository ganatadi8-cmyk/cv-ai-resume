import io
import re
import zipfile
from xml.sax.saxutils import escape

from app.schemas.ai import ResumeProfileInput

_ILLEGAL_XML_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")


def _xml_safe(text: str) -> str:
    return escape(_ILLEGAL_XML_RE.sub("", text or ""))


def _p(text: str, *, bold: bool = False, size_half_pt: int = 21, bullet: bool = False) -> str:
    rpr_parts = [f'<w:sz w:val="{size_half_pt}"/>']
    if bold:
        rpr_parts.append("<w:b/>")
    rpr = f"<w:rPr>{''.join(rpr_parts)}</w:rPr>"
    prefix = "• " if bullet else ""
    return (
        "<w:p>"
        f'<w:r>{rpr}<w:t xml:space="preserve">{_xml_safe(prefix + text)}</w:t></w:r>'
        "</w:p>"
    )


def _heading(title: str) -> str:
    return (
        "<w:p>"
        '<w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="0F766E"/></w:pBdr></w:pPr>'
        '<w:r><w:rPr><w:b/><w:color w:val="0F766E"/><w:sz w:val="22"/></w:rPr>'
        f'<w:t xml:space="preserve">{_xml_safe(title.upper())}</w:t></w:r>'
        "</w:p>"
    )


def render_resume_docx(profile: ResumeProfileInput) -> bytes:
    """Render an ATS-friendly single-column DOCX document containing all populated sections."""
    paragraphs: list[str] = []

    paragraphs.append(_p(profile.full_name.strip(), bold=True, size_half_pt=36))
    if profile.headline.strip():
        paragraphs.append(_p(profile.headline.strip(), bold=False, size_half_pt=22))

    contacts = [
        item.strip()
        for item in [profile.email, profile.phone, profile.location, *profile.links]
        if item and item.strip()
    ]
    if contacts:
        paragraphs.append(_p(" | ".join(contacts), size_half_pt=19))

    def add_summary() -> None:
        if profile.summary.strip():
            paragraphs.append(_heading("Summary"))
            paragraphs.append(_p(profile.summary.strip()))

    def add_education() -> None:
        if not profile.education:
            return
        paragraphs.append(_heading("Education"))
        for edu in profile.education:
            left = edu.institution.strip() or edu.degree.strip()
            paragraphs.append(_p(f"{left}\t{edu.year.strip()}" if edu.year.strip() else left, bold=True))
            deg_line = f"{edu.degree.strip()}\t{edu.details.strip()}" if edu.details.strip() else edu.degree.strip()
            if deg_line.strip():
                paragraphs.append(_p(deg_line))

    def add_experience() -> None:
        if not profile.experience:
            return
        paragraphs.append(_heading("Experience"))
        for exp in profile.experience:
            header = f"{exp.company}\t{exp.duration}".strip()
            paragraphs.append(_p(header, bold=True))
            role_line = f"{exp.role}\t{exp.location}".strip()
            if role_line:
                paragraphs.append(_p(role_line))
            for b in exp.bullets:
                paragraphs.append(_p(b, bullet=True))

    def add_projects() -> None:
        if not profile.projects:
            return
        paragraphs.append(_heading("Projects"))
        for proj in profile.projects:
            header = f"{proj.name}\t{proj.year}".strip()
            paragraphs.append(_p(header, bold=True))
            meta = " | ".join(x for x in (proj.type.strip(), proj.tech.strip()) if x)
            if meta:
                paragraphs.append(_p(meta))
            for b in proj.bullets:
                paragraphs.append(_p(b, bullet=True))
            if proj.learning_outcomes:
                paragraphs.append(_p("Learning Outcomes: " + ", ".join(proj.learning_outcomes), bullet=True))
            if proj.links:
                paragraphs.append(_p("Links: " + ", ".join(proj.links), bullet=True))

    def add_skills() -> None:
        if profile.skill_categories:
            paragraphs.append(_heading("Skills"))
            for cat, items in profile.skill_categories.items():
                if items:
                    paragraphs.append(_p(f"{cat}: {', '.join(items)}", bullet=True))
        elif profile.skills:
            paragraphs.append(_heading("Skills"))
            paragraphs.append(_p(", ".join(profile.skills)))

    def add_certifications() -> None:
        if not profile.certifications:
            return
        paragraphs.append(_heading("Certifications"))
        for cert in profile.certifications:
            paragraphs.append(_p(f"{cert.name}\t{cert.date}".strip(), bold=True))
            sub = [p for p in (cert.issuer.strip(), f"Credential ID: {cert.credential_id.strip()}" if cert.credential_id.strip() else "") if p]
            if sub:
                paragraphs.append(_p("\t".join(sub)))

    def add_interests() -> None:
        if not profile.hobbies and not profile.interests:
            return
        paragraphs.append(_heading("Hobbies & Interests"))
        if profile.hobbies:
            paragraphs.append(_p("Hobbies: " + ", ".join(profile.hobbies)))
        if profile.interests:
            paragraphs.append(_p("Interests: " + ", ".join(profile.interests)))

    def add_additional() -> None:
        for sec in profile.additional_sections:
            if not sec.content:
                continue
            paragraphs.append(_heading(sec.heading))
            for line in sec.content:
                paragraphs.append(_p(line, bullet=True))

    renderers = {
        "summary": add_summary,
        "education": add_education,
        "experience": add_experience,
        "projects": add_projects,
        "skills": add_skills,
        "certifications": add_certifications,
        "interests": add_interests,
        "additional_sections": add_additional,
    }
    order = [k for k in profile.section_order if k in renderers]
    for default_key in ("summary", "skills", "experience", "projects", "education", "certifications", "interests", "additional_sections"):
        if default_key not in order:
            order.append(default_key)
    for key in order:
        renderers[key]()

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(paragraphs)}"
        '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
        '<w:pgMar w:top="720" w:right="720" w:bottom="720" w:left="720"/></w:sectPr>'
        "</w:body></w:document>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="word/document.xml"/>'
        "</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", doc_xml)
    return buf.getvalue()
