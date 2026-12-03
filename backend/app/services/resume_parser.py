import io
from pathlib import Path

from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

from app.core.config import get_settings


class ResumeParser:
    async def parse(self, resume: UploadFile) -> str:
        filename = resume.filename or "resume"
        extension = Path(filename).suffix.lower()
        if extension not in {".txt", ".pdf"}:
            raise HTTPException(status_code=400, detail="Only TXT and PDF files are supported.")

        max_bytes = get_settings().max_upload_bytes
        content = await resume.read(max_bytes + 1)
        if not content:
            raise HTTPException(status_code=400, detail="Resume file is empty.")
        if len(content) > max_bytes:
            raise HTTPException(
                status_code=413,
                detail="Resume file exceeds the 5 MB limit.",
            )

        if extension == ".txt":
            return content.decode("utf-8", errors="ignore")

        if not content.lstrip().startswith(b"%PDF-"):
            raise HTTPException(status_code=400, detail="Could not read PDF resume.")

        try:
            reader = PdfReader(io.BytesIO(content))
            extracted = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Could not read PDF resume.") from exc

        if not extracted:
            raise HTTPException(
                status_code=400,
                detail="No selectable text found in PDF. Upload a text-based PDF or enter your details manually.",
            )
        return extracted

