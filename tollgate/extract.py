"""Pull plain text out of study materials: PDF, PPTX, DOCX, TXT, MD."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

SUPPORTED = {".pdf", ".pptx", ".docx", ".txt", ".md"}
PART_CHARS = 1500      # size of a "part" for formats without pages
BATCH_CHARS = 6000     # how much text goes into one generation request


@dataclass
class Chunk:
    location: str   # "page 12", "slide 3", "part 2"
    text: str


def _clean(text: str) -> str:
    text = text.replace("­", "")                 # soft hyphens
    text = re.sub(r"-\n(?=\w)", "", text)             # words split across lines
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def _split_parts(text: str, label: str = "part") -> list[Chunk]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: list[Chunk] = []
    buf = ""
    for p in paragraphs:
        if buf and len(buf) + len(p) > PART_CHARS:
            chunks.append(Chunk(f"{label} {len(chunks) + 1}", buf))
            buf = ""
        buf = f"{buf}\n\n{p}" if buf else p
    if buf:
        chunks.append(Chunk(f"{label} {len(chunks) + 1}", buf))
    return chunks


def _pdf(path: Path) -> list[Chunk]:
    import pymupdf

    chunks = []
    with pymupdf.open(path) as doc:
        for i, page in enumerate(doc):
            text = _clean(page.get_text("text"))
            if text:
                chunks.append(Chunk(f"page {i + 1}", text))
    return chunks


def _pptx(path: Path) -> list[Chunk]:
    from pptx import Presentation

    chunks = []
    for i, slide in enumerate(Presentation(str(path)).slides):
        parts = []
        for shape in slide.shapes:
            if shape.has_text_frame:
                parts.append(shape.text_frame.text)
            if getattr(shape, "has_table", False) and shape.has_table:
                for row in shape.table.rows:
                    parts.append(" | ".join(cell.text for cell in row.cells))
        if slide.has_notes_slide:
            parts.append(slide.notes_slide.notes_text_frame.text)
        text = _clean("\n".join(parts))
        if text:
            chunks.append(Chunk(f"slide {i + 1}", text))
    return chunks


def _docx(path: Path) -> list[Chunk]:
    from docx import Document

    doc = Document(str(path))
    parts = [p.text for p in doc.paragraphs if p.text.strip()]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return _split_parts(_clean("\n\n".join(parts)))


def _plain(path: Path) -> list[Chunk]:
    return _split_parts(_clean(path.read_text(encoding="utf-8", errors="replace")))


def extract(path: Path) -> list[Chunk]:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _pdf(path)
    if ext == ".pptx":
        return _pptx(path)
    if ext == ".docx":
        return _docx(path)
    if ext in {".txt", ".md"}:
        return _plain(path)
    raise ValueError(f"Unsupported file type: {ext}")


def batches(chunks: list[Chunk], max_chars: int = BATCH_CHARS) -> list[list[Chunk]]:
    """Group neighbouring chunks so each generation request gets ~max_chars of text."""
    groups: list[list[Chunk]] = []
    current: list[Chunk] = []
    size = 0
    for chunk in chunks:
        if current and size + len(chunk.text) > max_chars:
            groups.append(current)
            current, size = [], 0
        current.append(chunk)
        size += len(chunk.text)
    if current:
        groups.append(current)
    return groups
