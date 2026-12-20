"""Extract and chunk uploaded policy and reviewed actuary documents."""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
MAX_FILE_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class Passage:
    source: str
    location: str
    text: str
    kind: str  # "policy" or "actuary"


def _clean(text: str) -> str:
    return " ".join(text.split())


def _chunks(text: str, max_chars: int = 1400, overlap_words: int = 35) -> list[str]:
    words = text.split()
    if not words:
        return []
    result: list[str] = []
    start = 0
    while start < len(words):
        end = start
        size = 0
        while end < len(words) and (size + len(words[end]) + 1 <= max_chars or end == start):
            size += len(words[end]) + 1
            end += 1
        result.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start = max(start + 1, end - overlap_words)
    return result


def passages_from_text(name: str, text: str, kind: str, location: str) -> list[Passage]:
    """Chunk reviewed OCR text without needing to keep or send the image bytes."""
    return [Passage(name, location, chunk, kind) for chunk in _chunks(_clean(text))]


def extract_passages(
    name: str, data: bytes, kind: str, *, try_ocr: bool = True
) -> tuple[list[Passage], list[str]]:
    """Return passages and human-readable extraction warnings."""
    suffix = Path(name).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"Unsupported file type: {suffix or 'unknown'}")
    if len(data) > MAX_FILE_BYTES:
        raise ValueError(f"{name} is larger than the 20 MB per-file limit")
    if kind not in {"policy", "actuary"}:
        raise ValueError("Unknown document kind")

    units: list[tuple[str, str]] = []
    warnings: list[str] = []
    if suffix == ".pdf":
        import pymupdf

        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if pdf.is_encrypted:
                raise ValueError(f"{name} is password protected")
            for number, page in enumerate(pdf, 1):
                page_text = _clean(page.get_text("text", sort=True))
                if not page_text and try_ocr:
                    try:
                        text_page = page.get_textpage_ocr(language="eng", dpi=180, full=True)
                        page_text = _clean(page.get_text("text", textpage=text_page))
                    except Exception:
                        warnings.append(
                            f"{name}, page {number}: no selectable text and OCR was unavailable."
                        )
                elif not page_text:
                    warnings.append(f"{name}, page {number}: no selectable text.")
                if page_text:
                    units.append((f"page {number}", page_text))
    elif suffix == ".docx":
        from docx import Document

        document = Document(BytesIO(data))
        paragraphs = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                paragraphs.append(" | ".join(cell.text for cell in row.cells))
        units.append(("document", _clean("\n".join(paragraphs))))
    else:
        units.append(("document", _clean(data.decode("utf-8-sig"))))

    passages = [
        Passage(name, location, chunk, kind)
        for location, text in units
        for chunk in _chunks(text)
    ]
    if not passages:
        warnings.append(f"{name}: no readable text was found.")
    return passages, warnings
