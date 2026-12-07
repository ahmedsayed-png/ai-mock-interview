import hashlib
import io
import os
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from docx import Document
from pypdf import PdfReader

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}


class ResumeValidationError(ValueError):
    """Raised when an uploaded resume fails validation (type, size, empty, malformed)."""


class ScannedPDFUnsupportedError(ResumeValidationError):
    """Raised when a PDF contains no extractable text (likely scanned/image-only)."""


@dataclass
class ParsedResumeFile:
    original_filename: str
    stored_filename: str
    storage_path: str
    content_type: str
    file_size_bytes: int
    sha256_hash: str
    extracted_text: str


def _sanitize_filename(filename: str) -> str:
    base = os.path.basename(filename or "resume.txt").strip()
    return base[:200] or "resume.txt"


def _detect_file_type(filename: str, content: bytes) -> str:
    """Validate file content by magic bytes / structure, not solely by extension."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ResumeValidationError(
            f"Unsupported file extension '{ext or 'none'}'. Allowed formats: PDF, DOCX, TXT."
        )

    if ext == ".pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise ResumeValidationError("Invalid PDF file: missing %PDF- header signature.")
        return "application/pdf"

    if ext == ".docx":
        if not content.startswith(b"PK"):
            raise ResumeValidationError("Invalid DOCX file: missing ZIP/OOXML signature.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ResumeValidationError("Invalid DOCX file: missing word/document.xml.")
        except zipfile.BadZipFile as exc:
            raise ResumeValidationError("Malformed DOCX archive.") from exc
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

    # .txt validation: reject obvious binary files (null bytes)
    if b"\x00" in content:
        raise ResumeValidationError("Invalid TXT file: binary content detected.")
    return "text/plain"


def extract_text_from_bytes(filename: str, content: bytes) -> tuple[str, str]:
    """Extract text from PDF, DOCX, or TXT bytes. Returns (extracted_text, canonical_content_type)."""
    if not content:
        raise ResumeValidationError("Uploaded file is empty.")

    if len(content) > settings.MAX_RESUME_SIZE_BYTES:
        max_mb = round(settings.MAX_RESUME_SIZE_BYTES / (1024 * 1024), 2)
        raise ResumeValidationError(f"File exceeds maximum allowed size of {max_mb} MB.")

    content_type = _detect_file_type(filename, content)
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            pages_text = []
            for page in reader.pages:
                pages_text.append(page.extract_text() or "")
            text = "\n".join(pages_text).strip()
        except Exception as exc:
            raise ResumeValidationError(f"Failed to parse PDF file: {exc}") from exc

        if len("".join(text.split())) < 20:
            raise ScannedPDFUnsupportedError(
                "No extractable text found in PDF. Scanned or image-only PDFs are not supported "
                "without OCR; please upload a text-based PDF, DOCX, or TXT resume."
            )
        return text, content_type

    if ext == ".docx":
        try:
            doc = Document(io.BytesIO(content))
            parts = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
            for table in doc.tables:
                for row in table.rows:
                    row_cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                    if row_cells:
                        parts.append(" | ".join(row_cells))
            text = "\n".join(parts).strip()
        except Exception as exc:
            raise ResumeValidationError(f"Failed to parse DOCX file: {exc}") from exc

        if len("".join(text.split())) < 10:
            raise ResumeValidationError("DOCX file contains no readable resume text.")
        return text, content_type

    # .txt
    text: Optional[str] = None
    for encoding in ("utf-8", "utf-8-sig", "latin-1"):
        try:
            text = content.decode(encoding).strip()
            break
        except UnicodeDecodeError:
            continue
    if not text or len("".join(text.split())) < 10:
        raise ResumeValidationError("TXT file is empty or contains no readable resume text.")
    return text, content_type


def parse_and_store_resume(
    filename: str,
    content: bytes,
    upload_dir: Optional[str] = None,
) -> ParsedResumeFile:
    """Validate, extract text, and securely store an uploaded resume file."""
    safe_original = _sanitize_filename(filename)
    extracted_text, content_type = extract_text_from_bytes(safe_original, content)
    sha256_hash = hashlib.sha256(content).hexdigest()

    ext = Path(safe_original).suffix.lower()
    stored_filename = f"{uuid.uuid4().hex}{ext}"

    target_dir = Path(upload_dir or settings.RESUME_UPLOAD_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = (target_dir / stored_filename).resolve()

    # Path traversal guard
    if target_dir not in target_path.parents:
        raise ResumeValidationError("Unsafe storage path detected.")

    target_path.write_bytes(content)

    return ParsedResumeFile(
        original_filename=safe_original,
        stored_filename=stored_filename,
        storage_path=str(target_path),
        content_type=content_type,
        file_size_bytes=len(content),
        sha256_hash=sha256_hash,
        extracted_text=extracted_text,
    )


def delete_stored_resume_file(storage_path: Optional[str]) -> None:
    """Safely delete a stored resume file from disk if it exists within RESUME_UPLOAD_DIR."""
    if not storage_path:
        return
    try:
        base_dir = Path(settings.RESUME_UPLOAD_DIR).resolve()
        target = Path(storage_path).resolve()
        if base_dir in target.parents and target.is_file():
            target.unlink(missing_ok=True)
    except Exception as exc:
        logger.warning(f"Failed to remove resume file '{storage_path}': {exc}")
