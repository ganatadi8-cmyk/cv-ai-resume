import io
import zipfile
from xml.sax.saxutils import escape

from app.services.resume_importer import RawLine, ResumeImporter


def _build_minimal_docx(paragraphs: list[dict], rels: list[tuple[str, str]] | None = None) -> bytes:
    """Create a valid DOCX zip archive with custom Word styles, tabs, bullets, and hyperlinks."""
    p_xml: list[str] = []
    for p in paragraphs:
        ppr = []
        if p.get("style"):
            ppr.append(f'<w:pStyle w:val="{escape(p["style"])}"/>')
        if p.get("bullet"):
            ppr.append('<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>')
        ppr_xml = f"<w:pPr>{''.join(ppr)}</w:pPr>" if ppr else ""

        chunks = []
        for token in p.get("tokens", []):
            if token == "\t":
                chunks.append("<w:r><w:tab/></w:r>")
            elif isinstance(token, tuple) and token[0] == "link":
                rid, label = token[1], token[2]
                chunks.append(f'<w:hyperlink r:id="{escape(rid)}"><w:r><w:t>{escape(label)}</w:t></w:r></w:hyperlink>')
            else:
                chunks.append(f'<w:r><w:t xml:space="preserve">{escape(str(token))}</w:t></w:r>')
        p_xml.append(f"<w:p>{ppr_xml}{''.join(chunks)}</w:p>")

    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{''.join(p_xml)}</w:body></w:document>"
    )
    rels_items = "".join(
        f'<Relationship Id="{escape(rid)}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
        f'Target="{escape(target)}" TargetMode="External"/>'
        for rid, target in (rels or [])
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{rels_items}</Relationships>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml)
        zf.writestr("word/_rels/document.xml.rels", rels_xml)
    return buf.getvalue()


def test_parse_docx_with_mixed_heading_styles_wrapped_titles_and_all_sections(client):
    docx_bytes = _build_minimal_docx(
        paragraphs=[
            {"style": "Title", "tokens": ["Anil Tadi"]},
            {"tokens": ["9502571987 | ", ("link", "rId1", "aniltadi2004@gmail.com"), " | ", ("link", "rId2", "www.linkedin.com/in/anil-tadi-72566826b/")]},
            {"style": "Heading1", "tokens": ["SUMMARY"]},
            {"tokens": ["Mechanical student experienced in CAD design using CATIA V5 and programming with Java and MATLAB."]},
            {"style": "Heading1", "tokens": ["EDUCATION"]},
            {"tokens": ["\tGMR Institute of Technology (GMRIT)\t2022 – 2026"]},
            {"tokens": ["\tBachelor of Technology in Mechanical Engineering\tCGPA: 7.75 / 10"]},
            {"tokens": ["\tSamskara Bharathi Junior College\t2020 – 2022"]},
            {"tokens": ["\tIntermediate (MPC)\tPercentage: 66.4%"]},
            {"tokens": ["\tZPHS, R-Belagam\t2020"]},
            {"tokens": ["\tSecondary School Education (SSC)\tPercentage: 99%"]},
            {"style": "Heading1", "tokens": ["EXPERIENCE"]},
            {"tokens": ["\tBharat Heavy Electricals Limited (BHEL)\tJun 2024 – Jul 2024"]},
            {"tokens": ["\tEngineering Intern\tVisakhapatnam, Andhra Pradesh"]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["\tWorked on pressure vessel shells and boilers."]},
            {"tokens": ["\tKaynes Technology\tJul 2025 – Oct 2025"]},
            {"tokens": ["\tEngineering Intern\tHyderabad, Telangana"]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["\tWorked on PCB assembly and AOI inspection."]},
            {"style": "Heading1", "tokens": ["PROJECTS"]},
            {"style": "Heading2", "tokens": ["\tDevelopment of Automated Floor Cleaning Machine for Domestic Applications\t2024"]},
            {"tokens": ["Mid-Year / Academic Project"]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["\tDesigned an automated cleaning robot."]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["\tLearning Outcomes: Team Leadership, ANSYS Mechanical."]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["\tJournal Link: ", ("link", "rId3", "https://ijrpr.com/uploads/V5ISSUE11/IJRPR35599.pdf")]},
            {"style": "Heading2", "tokens": ["\tNumerical analysis of electro-thermal convection in a square cavity with vertically aligned and"]},
            {"style": "Heading2", "tokens": ["\tenergized elliptical obstacles\t2025"]},
            {"tokens": ["Final Year / Academic Project"]},
            # Bullets styled as Heading1 in Word must NOT become section headings!
            {"style": "Heading1", "bullet": True, "tokens": ["Developed LBM-based CFD model for ETHD convection."]},
            {"style": "Heading1", "bullet": True, "tokens": ["Learning Outcomes: LBM, CFD, MATLAB / Python (for simulation & ML)"]},
            {"style": "Heading1", "tokens": ["SKILLS"]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["Design & Simulation: CATIA V5, Autodesk Fusion 360, Ansys."]},
            {"style": "ListParagraph", "bullet": True, "tokens": ["Programming: Python, MATLAB."]},
            {"tokens": ["Engineering: Manufacturing Processes, Quality Control, Product Design."]},
            {"style": "Heading1", "tokens": ["CERTIFICATIONS"]},
            {"style": "Heading2", "tokens": ["\tPython for Data Science, AI & Development\tFeb 2024"]},
            {"tokens": ["\tIBM\tCredential ID: 9F4EATJ53LKM"]},
            {"style": "Heading2", "tokens": ["\tIntroduction to Programming with MATLAB\tFeb 2025"]},
            {"tokens": ["\tVanderbilt University\tCredential ID: 7NZUJW1C6OHA"]},
            {"style": "Heading2", "tokens": ["\tSimulation Analysis for Mechanical Engineers\tFeb 2024"]},
            {"tokens": ["\tAutodesk\tCredential ID: SU3A535V7GWX"]},
            {"tokens": ["\tMachine Learning for All\tFeb 2024"]},
            {"tokens": ["\tUniversity of London\tCredential ID: B68HNSMX5KCN"]},
            {"tokens": ["\tIntroduction to CATIA V5\tFeb 2025"]},
            {"tokens": ["\tEDUCBA\tCredential ID: VZBLB6CSRFUY"]},
            {"style": "Heading1", "tokens": ["HOBBIES & INTERESTS"]},
            {"tokens": ["Hobbies: Reading Books, Volleyball, Yoga."]},
            {"tokens": ["Interests: Defense Technologies, Geopolitics."]},
            {"style": "Heading1", "tokens": ["ACHIEVEMENTS"]},
            {"tokens": ["Published paper in IJRPR Vol 5."]},
        ],
        rels=[
            ("rId1", "mailto:aniltadi2004@gmail.com"),
            ("rId2", "https://www.linkedin.com/in/anil-tadi-72566826b/"),
            ("rId3", "https://ijrpr.com/uploads/V5ISSUE11/IJRPR35599.pdf"),
        ],
    )

    res = client.post(
        "/api/parse-resume",
        files={
            "resume": (
                "ANIL_RESUME-1.docx",
                docx_bytes,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert res.status_code == 200
    data = res.json()

    assert data["name"] == "Anil Tadi"
    assert data["contact"]["email"] == "aniltadi2004@gmail.com"
    assert data["contact"]["phone"] == "9502571987"
    assert data["contact"]["linkedin"] == "https://www.linkedin.com/in/anil-tadi-72566826b/"

    assert len(data["education"]) == 3
    assert "7.75" in data["education"][0]["score"]
    assert "66.4%" in data["education"][1]["score"]
    assert "99%" in data["education"][2]["score"]

    assert len(data["experience"]) == 2
    assert "BHEL" in data["experience"][0]["company"]
    assert "Kaynes" in data["experience"][1]["company"]
    assert len(data["experience"][0]["bullets"]) == 1
    assert len(data["experience"][1]["bullets"]) == 1

    assert len(data["projects"]) == 2
    assert "ijrpr.com/uploads/V5ISSUE11/IJRPR35599.pdf" in data["projects"][0]["links"][0]
    assert data["projects"][1]["title"] == (
        "Numerical analysis of electro-thermal convection in a square cavity with vertically aligned and energized elliptical obstacles"
    )
    assert data["projects"][1]["year"] == "2025"

    assert set(data["skills"]["categories"].keys()) == {"Design & Simulation", "Programming", "Engineering"}
    assert "Java" not in data["skills"]["all"]
    assert "Python" in data["skills"]["all"]

    assert len(data["certifications"]) == 5
    assert data["certifications"][0]["issuer"] == "IBM"
    assert data["certifications"][0]["credential_id"] == "9F4EATJ53LKM"

    assert "Yoga" in data["interests"]["hobbies"]
    assert "Geopolitics" in data["interests"]["interests"]
    assert data["additional_sections"] == [{"heading": "ACHIEVEMENTS", "content": ["Published paper in IJRPR Vol 5."]}]
    assert data["validation"]["unmapped_lines_count"] == 0


def test_parse_plain_text_and_pdf_artifact_cleanup(client):
    pasted = """
    Priya Sharma
    Phone-Alt+91 9876543210 | Envelopepriya@example.com | LINKEDINlinkedin.com/in/priya-sharma | Hyderabad, India
    CAREER OBJECTIVE
    Detail-oriented backend developer focused on reliable REST APIs.
    ACADEMICS
    NIT Warangal | B.Tech CSE | 2021 - 2025 | CGPA: 8.9/10
    WORK HISTORY
    Backend Intern | FinTech Corp | Bengaluru | May 2024 - Jul 2024
    - Built high-throughput FastAPI endpoints
    wrapped bullet continuation line for audit logs
    TECHNICAL SKILLS
    Backend: Python, FastAPI, SQL
    COURSES
    AWS Cloud Practitioner | Amazon Web Services | Jan 2025 | Credential ID: AWS-12345
    LANGUAGES
    English, Telugu, Hindi
    """
    res = client.post("/api/parse-resume", json={"raw_text": pasted})
    assert res.status_code == 200
    data = res.json()

    assert data["name"] == "Priya Sharma"
    assert data["contact"]["email"] == "priya@example.com"
    assert "+91 9876543210" in data["contact"]["phone"]
    assert data["contact"]["linkedin"] == "https://linkedin.com/in/priya-sharma"
    assert data["education"][0]["institution"] == "NIT Warangal"
    assert data["experience"][0]["company"] == "FinTech Corp"
    assert "wrapped bullet continuation line" in data["experience"][0]["bullets"][0]
    assert data["skills"]["categories"] == {"Backend": ["Python", "FastAPI", "SQL"]}
    assert data["certifications"][0]["credential_id"] == "AWS-12345"
    assert {"heading": "LANGUAGES", "content": ["English, Telugu, Hindi"]} in data["additional_sections"]


def test_skill_validator_strips_hallucinated_skills():
    skills_data = {
        "categories": {"Programming": ["Python", "RustHallucination"]},
        "all": ["Python", "RustHallucination"],
    }
    removed = ResumeImporter._validate_skills_against_source(skills_data, "Experienced in Python and SQL.")
    assert removed == ["RustHallucination"]
    assert skills_data["all"] == ["Python"]


def test_unmapped_lines_preserved_in_additional_sections():
    imp = ResumeImporter()
    lines = [
        RawLine(index=0, raw_text="John Doe", text="John Doe", left="John Doe"),
        RawLine(index=1, raw_text="UNKNOWN_CUSTOM_LINE", text="Published IEEE Paper", left="Published IEEE Paper"),
    ]
    # Simulate index 1 not being consumed during header if header already took name:
    # Header consumes all lines before first heading; test direct section unknown heading instead:
    res = imp.import_text("John Doe\nAWARDS\nDean List 2025")
    assert res["additional_sections"] == [{"heading": "AWARDS", "content": ["Dean List 2025"]}]


def test_parse_pdf_roundtrip_extracts_all_sections(client):
    from app.schemas.ai import (
        CertificationInput,
        EducationInput,
        ExperienceInput,
        ProjectInput,
        ResumeProfileInput,
    )
    from app.services.pdf_exporter import render_resume_pdf

    profile = ResumeProfileInput(
        full_name="Priya Sharma",
        email="priya@example.com",
        phone="9876543210",
        summary="Backend engineer experienced with FastAPI and PostgreSQL.",
        skills=["Python", "FastAPI", "PostgreSQL"],
        skill_categories={"Backend": ["Python", "FastAPI", "PostgreSQL"]},
        experience=[
            ExperienceInput(
                role="Backend Intern",
                company="FinTech Corp",
                location="Bengaluru",
                duration="May 2024 - Jul 2024",
                bullets=["Engineered REST endpoints with 99.9% uptime"],
            )
        ],
        projects=[
            ProjectInput(
                name="Ledger API",
                year="2024",
                type="Personal Project",
                bullets=["Built idempotent transaction processing"],
                learning_outcomes=["FastAPI", "PostgreSQL"],
            )
        ],
        education=[
            EducationInput(
                institution="NIT Warangal",
                degree="B.Tech CSE",
                year="2021 - 2025",
                details="CGPA: 8.9/10",
            )
        ],
        certifications=[
            CertificationInput(
                name="SQL Mastery",
                issuer="Coursera",
                date="Jan 2024",
                credential_id="SQL-9988",
            )
        ],
        hobbies=["Chess"],
        interests=["Distributed Systems"],
        template="modern",
    )
    pdf_bytes = render_resume_pdf(profile)
    res = client.post(
        "/api/parse-resume",
        files={"resume": ("priya.pdf", pdf_bytes, "application/pdf")},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["name"] == "Priya Sharma"
    assert data["contact"]["email"] == "priya@example.com"
    assert "Python" in data["skills"]["all"]
    assert len(data["education"]) >= 1
    assert len(data["certifications"]) >= 1
    assert "Chess" in data["interests"]["hobbies"]


def test_education_pairs_location_and_inline_cgpa_with_dates():
    imp = ResumeImporter()
    raw = """
    Ganapathi Tadi
    9502571987 | gana@example.com
    EDUCATION
    GMR Institute of Technology   Rajam, Andhra Pradesh
    B.Tech in Information Technology (CGPA: 8.5 / 10)   2024 - 2028
    Samskara Bharathi Junior College   Sompeta, Andhra Pradesh
    Intermediate (Class XII) - Percentage: 91.3%   2022 - 2024
    """
    res = imp.import_text(raw)
    assert len(res["education"]) == 2
    assert res["education"][0]["institution"] == "GMR Institute of Technology"
    assert res["education"][0]["degree"] == "B.Tech in Information Technology"
    assert "8.5 / 10" in res["education"][0]["score"]
    assert res["education"][0]["start"] == "2024"
    assert res["education"][0]["end"] == "2028"
    assert "91.3%" in res["education"][1]["score"]


def test_importer_keeps_all_caps_name_and_pipe_header_out_of_additional_sections():
    imp = ResumeImporter()
    raw = """
    TADI GANAPATHI
    Full-Stack Developer|Software Engineering Undergraduate
    Sompeta, Andhra Pradesh, India|ganatadi8@gmail.com|+91 6304248103
    linkedin.com/in/ganapathi-tadi-964404395|github.com/ganatadi8-cmyk|gana-portfolio.vercel.app
    SUMMARY
    CS undergraduate building Python and React apps.
    ACHIEVEMENTS
    Hackathon Winner: Secured 1st place for Smart Study Hub.
    """
    res = imp.import_text(raw)
    assert res["name"] == "TADI GANAPATHI"
    assert res["contact"]["email"] == "ganatadi8@gmail.com"
    assert "+91 6304248103" in res["contact"]["phone"]
    assert "linkedin.com/in/ganapathi-tadi-964404395" in res["contact"]["linkedin"]
    assert "github.com/ganatadi8-cmyk" in res["contact"]["github"]
    assert any("gana-portfolio.vercel.app" in u for u in res["contact"]["links"])
    assert "Developer" in res["contact"]["headline"]
    assert len(res["additional_sections"]) == 1
    assert res["additional_sections"][0]["heading"] == "ACHIEVEMENTS"
