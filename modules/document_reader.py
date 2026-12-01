"""Local PDF/DOCX reading with page tracking and upload validation."""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from config import settings


class InvalidDocumentError(ValueError):
    pass


@dataclass
class Page:
    number: int
    text: str


def validate_upload(name: str, data: bytes) -> str:
    """Validate extension, size and magic bytes. Returns the extension."""
    ext = Path(name).suffix.lower()
    if ext not in settings.ALLOWED_UPLOAD_EXT:
        raise InvalidDocumentError(f"Unsupported file type '{ext}'. Only PDF and DOCX are allowed.")
    if len(data) == 0:
        raise InvalidDocumentError("File is empty.")
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise InvalidDocumentError(f"File exceeds {settings.MAX_UPLOAD_MB} MB limit.")
    if ext == ".pdf" and not data.lstrip()[:5] == b"%PDF-":
        raise InvalidDocumentError("File content is not a valid PDF.")
    if ext == ".docx" and data[:2] != b"PK":
        raise InvalidDocumentError("File content is not a valid DOCX.")
    return ext


def read_bytes(data: bytes, ext: str) -> list[Page]:
    if ext == ".pdf":
        return _read_pdf(data)
    if ext == ".docx":
        return _read_docx(data)
    raise InvalidDocumentError(f"Unsupported file type '{ext}'.")


def read_path(path: Path) -> list[Page]:
    path = Path(path)
    return read_bytes(path.read_bytes(), path.suffix.lower())


def _read_pdf(data: bytes) -> list[Page]:
    import pymupdf
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as e:  # noqa: BLE001
        raise InvalidDocumentError("Could not open PDF.") from e
    pages = [Page(i + 1, p.get_text()) for i, p in enumerate(doc)]
    doc.close()
    return pages


def _read_docx(data: bytes) -> list[Page]:
    """DOCX has no fixed pages: explicit page breaks are honoured, otherwise ~3000 chars = 1 pseudo page."""
    import docx
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:  # noqa: BLE001
        raise InvalidDocumentError("Could not open DOCX.") from e
    pages, buf, n = [], [], 1
    for para in d.paragraphs:
        has_break = 'w:br w:type="page"' in para._p.xml
        buf.append(para.text)
        if has_break or sum(len(x) for x in buf) > 3000:
            pages.append(Page(n, "\n".join(buf)))
            buf, n = [], n + 1
    for table in d.tables:
        for row in table.rows:
            buf.append(" | ".join(c.text for c in row.cells))
    if buf:
        pages.append(Page(n, "\n".join(buf)))
    return pages


def chunk_pages(pages: list[Page], words: int | None = None, overlap: int | None = None) -> list[dict]:
    """Word-based chunks that keep their source page."""
    words = words or settings.CHUNK_WORDS
    overlap = settings.CHUNK_OVERLAP if overlap is None else overlap
    chunks = []
    for p in pages:
        toks = p.text.split()
        if not toks:
            continue
        step = max(1, words - overlap)
        for start in range(0, len(toks), step):
            piece = toks[start:start + words]
            if len(piece) < 8 and start > 0:
                break
            chunks.append({"page": p.number, "text": " ".join(piece)})
            if start + words >= len(toks):
                break
    return chunks
