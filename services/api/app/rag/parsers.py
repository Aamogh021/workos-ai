"""Document text extractors for .pdf, .docx, .txt, .md, and .csv.

Parsers return `ParsedBlock`s that preserve structural metadata:
page numbers (PDF), section headings (Markdown/DOCX/text), and row
numbers (CSV, 1-based including the header row).
"""

import csv
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

import docx
from pypdf import PdfReader

SUPPORTED_SUFFIXES = (".pdf", ".docx", ".txt", ".md", ".csv")

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


class DocumentParseError(ValueError):
    """Raised when a document cannot be parsed."""


class UnsupportedDocumentTypeError(DocumentParseError):
    """Raised for file types with no registered parser."""


@dataclass(frozen=True, slots=True)
class ParsedBlock:
    """A structurally coherent piece of extracted text."""

    text: str
    page: int | None = None
    section: str | None = None
    row: int | None = None


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    """The result of parsing one uploaded file."""

    source_type: str
    blocks: list[ParsedBlock] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(block.text for block in self.blocks)


def parse_document(filename: str, data: bytes) -> ParsedDocument:
    """Parse `data` according to the filename suffix."""
    suffix = Path(filename).suffix.lower()

    if suffix == ".pdf":
        return _parse_pdf(data)
    if suffix == ".docx":
        return _parse_docx(data)
    if suffix == ".txt":
        return ParsedDocument(source_type="txt", blocks=_text_blocks(_decode(data)))
    if suffix == ".md":
        return ParsedDocument(source_type="md", blocks=_text_blocks(_decode(data)))
    if suffix == ".csv":
        return _parse_csv(data)

    raise UnsupportedDocumentTypeError(
        f"Unsupported document type '{suffix or '(none)'}'; "
        f"supported: {', '.join(SUPPORTED_SUFFIXES)}."
    )


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DocumentParseError(f"Document is not valid UTF-8 text: {exc}") from exc


def _text_blocks(text: str) -> list[ParsedBlock]:
    """Split plain/Markdown text into paragraph blocks tracking headings."""
    blocks: list[ParsedBlock] = []
    section: str | None = None
    paragraph_lines: list[str] = []

    def flush() -> None:
        nonlocal paragraph_lines
        content = "\n".join(paragraph_lines).strip()
        if content:
            blocks.append(ParsedBlock(text=content, section=section))
        paragraph_lines = []

    for line in text.splitlines():
        heading = _HEADING_RE.match(line)
        if heading:
            flush()
            section = heading.group(2)
        elif not line.strip():
            flush()
        else:
            paragraph_lines.append(line.rstrip())
    flush()
    return blocks


def _parse_pdf(data: bytes) -> ParsedDocument:
    try:
        reader = PdfReader(io.BytesIO(data))
        blocks: list[ParsedBlock] = []
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                blocks.append(ParsedBlock(text=page_text, page=page_number))
    except Exception as exc:
        raise DocumentParseError(f"Failed to parse PDF document: {exc}") from exc
    return ParsedDocument(source_type="pdf", blocks=blocks)


def _parse_docx(data: bytes) -> ParsedDocument:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentParseError(f"Failed to parse DOCX document: {exc}") from exc

    blocks: list[ParsedBlock] = []
    section: str | None = None

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        style_name = paragraph.style.name if paragraph.style is not None else ""
        if style_name.startswith("Heading"):
            if text:
                section = text
            continue
        if text:
            blocks.append(ParsedBlock(text=text, section=section))

    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                blocks.append(ParsedBlock(text=" | ".join(cells), section=section))

    return ParsedDocument(source_type="docx", blocks=blocks)


def _parse_csv(data: bytes) -> ParsedDocument:
    text = _decode(data)
    try:
        rows = [
            row
            for row in csv.reader(io.StringIO(text))
            if any(cell.strip() for cell in row)
        ]
    except csv.Error as exc:
        raise DocumentParseError(f"Failed to parse CSV document: {exc}") from exc

    if not rows:
        return ParsedDocument(source_type="csv", blocks=[])

    header = [cell.strip() for cell in rows[0]]
    blocks: list[ParsedBlock] = []
    for row_number, row in enumerate(rows[1:], start=2):
        parts: list[str] = []
        for index, cell in enumerate(row):
            value = cell.strip()
            if not value:
                continue
            if index < len(header) and header[index]:
                parts.append(f"{header[index]}: {value}")
            else:
                parts.append(value)
        if parts:
            blocks.append(ParsedBlock(text=", ".join(parts), row=row_number))

    return ParsedDocument(source_type="csv", blocks=blocks)
