from dataclasses import dataclass

from app.schemas.ai import ResumeProfileInput

PAGE_WIDTH = 612.0
PAGE_HEIGHT = 792.0


@dataclass(frozen=True)
class TemplateSpec:
    margin_x: float
    margin_top: float
    margin_bottom: float
    body_font: str
    bold_font: str
    accent_rgb: tuple[float, float, float]
    ink_rgb: tuple[float, float, float]
    muted_rgb: tuple[float, float, float]
    name_size: float
    heading_size: float
    body_size: float
    line_height: float
    section_gap: float


TEMPLATES: dict[str, TemplateSpec] = {
    "classic": TemplateSpec(
        margin_x=48.0,
        margin_top=46.0,
        margin_bottom=44.0,
        body_font="F3",
        bold_font="F4",
        accent_rgb=(0.06, 0.09, 0.16),
        ink_rgb=(0.09, 0.13, 0.20),
        muted_rgb=(0.28, 0.33, 0.41),
        name_size=19.0,
        heading_size=10.5,
        body_size=10.0,
        line_height=13.5,
        section_gap=11.0,
    ),
    "modern": TemplateSpec(
        margin_x=48.0,
        margin_top=44.0,
        margin_bottom=44.0,
        body_font="F1",
        bold_font="F2",
        accent_rgb=(0.06, 0.46, 0.43),
        ink_rgb=(0.09, 0.13, 0.20),
        muted_rgb=(0.30, 0.37, 0.45),
        name_size=20.0,
        heading_size=10.5,
        body_size=10.0,
        line_height=14.0,
        section_gap=12.0,
    ),
    "compact": TemplateSpec(
        margin_x=38.0,
        margin_top=36.0,
        margin_bottom=36.0,
        body_font="F1",
        bold_font="F2",
        accent_rgb=(0.12, 0.16, 0.23),
        ink_rgb=(0.09, 0.13, 0.20),
        muted_rgb=(0.30, 0.35, 0.42),
        name_size=17.5,
        heading_size=9.5,
        body_size=9.2,
        line_height=12.2,
        section_gap=8.5,
    ),
}


def _to_winansi_escaped(text: str) -> str:
    normalized = (
        text.replace("\u2022", "-")
        .replace("\u2013", "-")
        .replace("\u2014", "--")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
    )
    raw = normalized.encode("cp1252", errors="replace").decode("latin-1")
    return raw.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _approx_char_width(font_size: float, bold: bool = False) -> float:
    return font_size * (0.51 if bold else 0.46)


def _wrap_text(text: str, max_width: float, font_size: float, bold: bool = False) -> list[str]:
    words = text.split()
    if not words:
        return []
    max_chars = max(16, int(max_width / _approx_char_width(font_size, bold)))
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        if len(candidate) <= max_chars:
            current = candidate
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


class _PdfCanvas:
    def __init__(self, spec: TemplateSpec) -> None:
        self.spec = spec
        self.pages: list[list[str]] = [[]]
        self.y = PAGE_HEIGHT - spec.margin_top

    @property
    def content_width(self) -> float:
        return PAGE_WIDTH - (2 * self.spec.margin_x)

    def _cmd(self, instruction: str) -> None:
        self.pages[-1].append(instruction)

    def ensure_space(self, height: float) -> None:
        if self.y - height < self.spec.margin_bottom:
            self.pages.append([])
            self.y = PAGE_HEIGHT - self.spec.margin_top

    def draw_text(
        self,
        text: str,
        x: float,
        size: float,
        font: str,
        rgb: tuple[float, float, float],
        line_advance: float,
    ) -> None:
        self.ensure_space(line_advance)
        r, g, b = rgb
        escaped = _to_winansi_escaped(text)
        self._cmd(
            f"BT /{font} {size:.2f} Tf {r:.3f} {g:.3f} {b:.3f} rg "
            f"1 0 0 1 {x:.2f} {self.y:.2f} Tm ({escaped}) Tj ET"
        )
        self.y -= line_advance

    def draw_rule(self, rgb: tuple[float, float, float], width: float = 0.75) -> None:
        r, g, b = rgb
        x1 = self.spec.margin_x
        x2 = PAGE_WIDTH - self.spec.margin_x
        self._cmd(
            f"{width:.2f} w {r:.3f} {g:.3f} {b:.3f} RG "
            f"{x1:.2f} {self.y:.2f} m {x2:.2f} {self.y:.2f} l S"
        )

    def draw_section_heading(self, title: str) -> None:
        self.y -= self.spec.section_gap
        self.ensure_space(self.spec.line_height * 2)
        self.draw_text(
            title.upper(),
            self.spec.margin_x,
            self.spec.heading_size,
            self.spec.bold_font,
            self.spec.accent_rgb,
            self.spec.line_height * 0.78,
        )
        self.draw_rule(self.spec.accent_rgb, width=0.8 if self.spec.accent_rgb != (0.06, 0.09, 0.16) else 0.6)
        self.y -= self.spec.line_height * 0.85

    def build_bytes(self) -> bytes:
        objects: list[bytes] = []

        # 1: Catalog, 2: Pages
        # 3..6: Standard fonts with WinAnsiEncoding
        # 7+: Page + Content objects
        page_obj_ids: list[int] = []
        next_id = 7
        page_entries: list[tuple[int, int, bytes]] = []
        for commands in self.pages:
            stream_data = "\n".join(commands).encode("latin-1")
            page_id = next_id
            content_id = next_id + 1
            next_id += 2
            page_obj_ids.append(page_id)
            page_entries.append((page_id, content_id, stream_data))

        kids_ref = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
        font_res = (
            "<< /F1 3 0 R /F2 4 0 R /F3 5 0 R /F4 6 0 R >>"
        )

        objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
        objects.append(
            f"2 0 obj\n<< /Type /Pages /Kids [ {kids_ref} ] /Count {len(page_obj_ids)} >>\nendobj\n".encode("ascii")
        )
        objects.append(
            b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>\nendobj\n"
        )
        objects.append(
            b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>\nendobj\n"
        )
        objects.append(
            b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Times-Roman /Encoding /WinAnsiEncoding >>\nendobj\n"
        )
        objects.append(
            b"6 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold /Encoding /WinAnsiEncoding >>\nendobj\n"
        )

        for page_id, content_id, stream_data in page_entries:
            page_obj = (
                f"{page_id} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {int(PAGE_WIDTH)} {int(PAGE_HEIGHT)}] "
                f"/Resources << /Font {font_res} >> /Contents {content_id} 0 R >>\n"
                "endobj\n"
            ).encode("ascii")
            content_obj = (
                f"{content_id} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
                + stream_data
                + b"\nendstream\nendobj\n"
            )
            objects.append(page_obj)
            objects.append(content_obj)

        out = bytearray(b"%PDF-1.4\n")
        offsets: list[int] = [0]
        for obj in objects:
            offsets.append(len(out))
            out.extend(obj)

        xref_start = len(out)
        out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
        out.extend(b"0000000000 65535 f \n")
        for offset in offsets[1:]:
            out.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
        out.extend(
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_start}\n%%EOF\n".encode(
                "ascii"
            )
        )
        return bytes(out)


def render_resume_pdf(profile: ResumeProfileInput) -> bytes:
    """Render an ATS-friendly, single-column, text-selectable PDF matching the preview template."""
    spec = TEMPLATES.get(profile.template, TEMPLATES["classic"])
    canvas = _PdfCanvas(spec)
    width = canvas.content_width

    if profile.template == "modern":
        r, g, b = spec.accent_rgb
        canvas._cmd(
            f"3 w {r:.3f} {g:.3f} {b:.3f} RG "
            f"{spec.margin_x:.2f} {PAGE_HEIGHT - 24:.2f} m "
            f"{PAGE_WIDTH - spec.margin_x:.2f} {PAGE_HEIGHT - 24:.2f} l S"
        )

    for line in _wrap_text(profile.full_name.strip(), width, spec.name_size, bold=True):
        canvas.draw_text(
            line,
            spec.margin_x,
            spec.name_size,
            spec.bold_font,
            spec.ink_rgb,
            spec.name_size * 1.2,
        )

    if profile.headline.strip():
        for line in _wrap_text(profile.headline.strip(), width, spec.body_size + 0.8):
            canvas.draw_text(
                line,
                spec.margin_x,
                spec.body_size + 0.8,
                spec.body_font,
                spec.accent_rgb,
                spec.line_height,
            )

    contacts = [
        item.strip()
        for item in [profile.email, profile.phone, profile.location, *profile.links]
        if item and item.strip()
    ]
    if contacts:
        contact_line = " | ".join(contacts)
        for line in _wrap_text(contact_line, width, spec.body_size - 0.5):
            canvas.draw_text(
                line,
                spec.margin_x,
                spec.body_size - 0.5,
                spec.body_font,
                spec.muted_rgb,
                spec.line_height * 0.92,
            )

    if profile.summary.strip():
        canvas.draw_section_heading("Professional Summary")
        for line in _wrap_text(profile.summary.strip(), width, spec.body_size):
            canvas.draw_text(
                line, spec.margin_x, spec.body_size, spec.body_font, spec.ink_rgb, spec.line_height
            )

    if profile.skills:
        canvas.draw_section_heading("Skills")
        skills_text = ", ".join(profile.skills)
        for line in _wrap_text(skills_text, width, spec.body_size):
            canvas.draw_text(
                line, spec.margin_x, spec.body_size, spec.body_font, spec.ink_rgb, spec.line_height
            )

    if profile.experience:
        canvas.draw_section_heading("Experience")
        for exp in profile.experience:
            title_parts = [f"{exp.role} - {exp.company}"]
            if exp.duration.strip():
                title_parts.append(f"({exp.duration.strip()})")
            for line in _wrap_text(" ".join(title_parts), width, spec.body_size, bold=True):
                canvas.draw_text(
                    line,
                    spec.margin_x,
                    spec.body_size,
                    spec.bold_font,
                    spec.ink_rgb,
                    spec.line_height,
                )
            for bullet in exp.bullets:
                wrapped = _wrap_text(f"- {bullet}", width - 10, spec.body_size)
                for idx, line in enumerate(wrapped):
                    x_pos = spec.margin_x + (10 if idx == 0 else 17)
                    canvas.draw_text(
                        line, x_pos, spec.body_size, spec.body_font, spec.ink_rgb, spec.line_height
                    )
            canvas.y -= 4.0

    if profile.projects:
        canvas.draw_section_heading("Projects")
        for proj in profile.projects:
            header = f"{proj.name} ({proj.tech.strip()})" if proj.tech.strip() else proj.name
            for line in _wrap_text(header, width, spec.body_size, bold=True):
                canvas.draw_text(
                    line,
                    spec.margin_x,
                    spec.body_size,
                    spec.bold_font,
                    spec.ink_rgb,
                    spec.line_height,
                )
            for bullet in proj.bullets:
                wrapped = _wrap_text(f"- {bullet}", width - 10, spec.body_size)
                for idx, line in enumerate(wrapped):
                    x_pos = spec.margin_x + (10 if idx == 0 else 17)
                    canvas.draw_text(
                        line, x_pos, spec.body_size, spec.body_font, spec.ink_rgb, spec.line_height
                    )
            canvas.y -= 4.0

    if profile.education:
        canvas.draw_section_heading("Education")
        for edu in profile.education:
            header_bits = [f"{edu.degree} - {edu.institution}"]
            if edu.year.strip():
                header_bits.append(f"({edu.year.strip()})")
            for line in _wrap_text(" ".join(header_bits), width, spec.body_size, bold=True):
                canvas.draw_text(
                    line,
                    spec.margin_x,
                    spec.body_size,
                    spec.bold_font,
                    spec.ink_rgb,
                    spec.line_height,
                )
            if edu.details.strip():
                for line in _wrap_text(edu.details.strip(), width - 10, spec.body_size):
                    canvas.draw_text(
                        line,
                        spec.margin_x + 10,
                        spec.body_size,
                        spec.body_font,
                        spec.muted_rgb,
                        spec.line_height,
                    )

    return canvas.build_bytes()
