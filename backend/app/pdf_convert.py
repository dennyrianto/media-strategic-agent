"""PDF -> Markdown conversion ("PDF to Markdown" tool).

Hybrid strategy:
  1. "text": read the text that is really inside the PDF (exact, free, no AI).
  2. "ai":   if the PDF looks scanned (little/no selectable text) or the text is
             garbled, let Gemini read the pages as images and transcribe them.

This module is self-contained: it does not touch the 6 workflow steps.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import io
import logging
import re
import statistics
from dataclasses import dataclass, field
from typing import Literal

import pdfplumber
from google.genai import types

from .config import Settings
from .gemini import GeminiError, GeminiService, bytes_part, text_part
from .models import CamelModel

log = logging.getLogger("pdf_convert")

Method = Literal["auto", "text", "ai"]

# A page counts as "has text" when it has at least this many non-space characters.
MIN_CHARS_PER_PAGE = 25
# Share of pages that must have text for the exact-text result to be trusted.
MIN_TEXT_PAGE_RATIO = 0.85
# More than this share of broken characters = garbled text (bad font encoding).
MAX_GARBLED_RATIO = 0.02

# Bullet markers. Many PDFs store the bullet glyph as an unreadable code like "(cid:127)",
# so that form counts as a bullet too (and is not counted as garbled text).
_BULLET_RE = re.compile(
    r"^(?:(?:[\u2022\u25cf\u25aa\u25a0\u25e6\u2023\u2043\u00b7\u2219\u25ba\u27a2\uf0b7\uf0a7]|\(cid:\d+\))\s*"
    r"|[\u2013\u2014*-]\s+)"  # plain dashes/asterisks only count with a space ("-5%" is not a bullet)
)
_NUMBERED_RE = re.compile(r"^(\d{1,2}[.)])\s+")


# --------------------------------------------------------------------------
# Wire models (camelCase JSON, same convention as the rest of the API)
# --------------------------------------------------------------------------
class PdfToMarkdownRequest(CamelModel):
    file_base64: str
    file_name: str | None = None
    # auto = try exact text first, fall back to AI. text / ai force one method.
    method: Method = "auto"


class PdfToMarkdownResponse(CamelModel):
    markdown: str
    method: Literal["text", "ai"]
    pages: int
    notes: list[str]


@dataclass
class LocalResult:
    markdown: str
    pages: int
    usable: bool
    reason: str = ""
    notes: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------
# Local (exact text) extraction
# --------------------------------------------------------------------------
def _escape_cell(value: object) -> str:
    text = "" if value is None else str(value)
    return re.sub(r"\s*\n\s*", " ", text).replace("|", "\\|").strip()


def _table_to_markdown(rows: list[list[object]]) -> str:
    rows = [r for r in rows if r and any(_escape_cell(c) for c in r)]
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    grid = [[_escape_cell(c) for c in r] + [""] * (width - len(r)) for r in rows]
    lines = ["| " + " | ".join(grid[0]) + " |", "| " + " | ".join(["---"] * width) + " |"]
    lines += ["| " + " | ".join(r) + " |" for r in grid[1:]]
    return "\n".join(lines)


def _line_text(raw: str) -> str:
    text = raw.strip()
    if _BULLET_RE.match(text):
        return "- " + _BULLET_RE.sub("", text, count=1).strip()
    return text


def _page_to_markdown(page: pdfplumber.page.Page) -> tuple[str, int]:
    """Returns (markdown, number_of_text_characters) for one page."""
    items: list[tuple[float, str]] = []

    tables = []
    try:
        tables = page.find_tables()
    except Exception:  # noqa: BLE001 - table detection is best-effort
        log.debug("Table detection failed on page %s", page.page_number, exc_info=True)

    for table in tables:
        md = _table_to_markdown(table.extract())
        if md:
            items.append((table.bbox[1], md))

    def in_table(line: dict) -> bool:
        mid = (line["top"] + line["bottom"]) / 2
        return any(t.bbox[1] - 1 <= mid <= t.bbox[3] + 1 for t in tables)

    lines = [ln for ln in page.extract_text_lines(return_chars=True) if ln["text"].strip()]
    sizes = [
        statistics.median(c["size"] for c in ln["chars"] if c.get("size"))
        for ln in lines
        if any(c.get("size") for c in ln["chars"])
    ]
    body = statistics.median(sizes) if sizes else 0.0

    char_count = 0
    for ln in lines:
        text = ln["text"].strip()
        char_count += len(re.sub(r"\s", "", text))
        if in_table(ln):
            continue
        size = (
            statistics.median(c["size"] for c in ln["chars"] if c.get("size"))
            if any(c.get("size") for c in ln["chars"])
            else body
        )
        out = _line_text(text)
        if body and len(text) <= 110 and not out.startswith("- "):
            if size >= body * 1.5:
                out = f"# {text}"
            elif size >= body * 1.2:
                out = f"## {text}"
        elif _NUMBERED_RE.match(text):
            out = text
        items.append((ln["top"], out))

    items.sort(key=lambda it: it[0])

    # Join: consecutive plain lines flow into one paragraph; headings, tables and
    # bullets stay on their own lines.
    parts: list[str] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            parts.append(" ".join(paragraph))
            paragraph.clear()

    prev_bottom: float | None = None
    for top, out in items:
        is_block = out.startswith(("#", "|", "- "))
        if is_block:
            flush()
            parts.append(out)
        else:
            gap_break = prev_bottom is not None and top - prev_bottom > (body or 10) * 1.1
            if gap_break:
                flush()
            if _NUMBERED_RE.match(out):
                flush()
                parts.append(out)
            else:
                paragraph.append(out)
        prev_bottom = top + (body or 10)
    flush()

    # Consecutive bullets form one tight list; everything else is a separate block.
    out_md = ""
    prev = ""
    for part in (p for p in parts if p.strip()):
        if not out_md:
            out_md = part
        else:
            out_md += ("\n" if prev.startswith("- ") and part.startswith("- ") else "\n\n") + part
        prev = part
    return out_md, char_count


def extract_local(pdf_bytes: bytes, *, max_pages: int) -> LocalResult:
    """Read the PDF's own text. Raises GeminiError (HTTP 422) for unreadable files."""
    try:
        pdf = pdfplumber.open(io.BytesIO(pdf_bytes))
    except Exception as exc:  # noqa: BLE001
        name = type(exc).__name__
        if "Password" in name:
            raise GeminiError("This PDF is password-protected. Remove the password and try again.", 422) from exc
        raise GeminiError("Could not open this file as a PDF. It may be damaged.", 422) from exc

    with pdf:
        total = len(pdf.pages)
        if total == 0:
            raise GeminiError("This PDF has no pages.", 422)
        if total > max_pages:
            raise GeminiError(
                f"This PDF has {total} pages; the limit is {max_pages}. Split it and convert it in parts.",
                413,
            )

        page_markdown: list[str] = []
        text_pages = 0
        total_chars = 0
        for page in pdf.pages:
            try:
                md, chars = _page_to_markdown(page)
            except Exception:  # noqa: BLE001 - one bad page must not sink the document
                log.warning("Could not read page %s", page.page_number, exc_info=True)
                md, chars = "", 0
            total_chars += chars
            if chars >= MIN_CHARS_PER_PAGE:
                text_pages += 1
            page_markdown.append(md)

    markdown = "\n\n".join(
        f"<!-- Page {i} -->\n\n{md}".rstrip() for i, md in enumerate(page_markdown, start=1)
    ).strip()

    broken = markdown.count("\ufffd") + markdown.count("(cid:")
    garbled_ratio = broken / max(1, total_chars)
    ratio = text_pages / total

    if ratio < MIN_TEXT_PAGE_RATIO:
        empty = total - text_pages
        reason = (
            f"{empty} of {total} page(s) have little or no selectable text "
            "(the PDF looks scanned or image-based)."
        )
        return LocalResult(markdown, total, False, reason)
    if garbled_ratio > MAX_GARBLED_RATIO:
        return LocalResult(
            markdown, total, False, "The text inside the PDF is garbled (broken font encoding)."
        )
    return LocalResult(markdown, total, True)


# --------------------------------------------------------------------------
# Gemini fallback (reads page images; handles scans and scanned slides)
# --------------------------------------------------------------------------
AI_PROMPT = """You convert a PDF into clean Markdown. The PDF may be a text document, a scan,
or a scan of presentation slides (PPT).

RULES
- Transcribe faithfully. Do NOT summarize, shorten, interpret, translate or add anything.
  Keep the original language (Indonesian stays Indonesian, English stays English).
- Keep every number, percentage, date, currency amount, name and brand exactly as written.
- If text is unreadable, write [unreadable]. Never guess missing words or digits.
- Put <!-- Page N --> on its own line before the content of each page (N = page number).
- Use # / ## / ### for titles and headings and "- " for bullets. Keep nested bullet levels.
- Tables become Markdown tables. Keep all rows and columns.
- Slides: use the slide title as a heading, then its bullets. Ignore repeated footers,
  logos, watermarks and slide numbers.
- Charts, diagrams and photos: write one italic line like *[Chart: monthly sales, Jan 120, Feb 150]*
  that includes any numbers or labels visible on it. Do not describe decoration.
- Output ONLY the Markdown. No introduction, no closing remarks, no code fences around it.
"""

_OUTER_FENCE_RE = re.compile(r"^\s*```(?:markdown|md)?\s*\n(.*?)\n```\s*$", re.DOTALL | re.IGNORECASE)


def clean_ai_markdown(text: str) -> str:
    text = text.strip()
    match = _OUTER_FENCE_RE.match(text)
    if match:
        text = match.group(1).strip()
    return text


async def convert_with_ai(
    gemini: GeminiService, pdf_bytes: bytes, settings: Settings
) -> tuple[str, list[str]]:
    contents = [bytes_part(base64.b64encode(pdf_bytes).decode("ascii"), "application/pdf"), text_part(AI_PROMPT)]
    config = types.GenerateContentConfig(
        temperature=0.0, max_output_tokens=settings.gemini_max_output_tokens_pdf
    )
    # `_generate` already retries temporary Google errors and wraps API errors.
    resp = await gemini._generate(  # noqa: SLF001
        model=settings.gemini_model_text, contents=contents, config=config
    )
    markdown = clean_ai_markdown(resp.text or "")
    if not markdown:
        raise GeminiError("The AI returned no text for this PDF. Please try again.", 502)

    notes: list[str] = []
    if resp.candidates:
        finish = str(resp.candidates[0].finish_reason or "")
        if "MAX_TOKENS" in finish:
            notes.append(
                "The AI output reached its length limit, so the end of the document may be missing. "
                "Split the PDF into smaller parts and convert them separately."
            )
    return markdown, notes


# --------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------
def decode_pdf(b64: str, *, max_bytes: int) -> bytes:
    payload = b64.split(",", 1)[1] if b64.startswith("data:") else b64
    try:
        data = base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as exc:
        raise GeminiError("The uploaded file could not be decoded.", 422) from exc
    if not data.lstrip()[:5] == b"%PDF-":
        raise GeminiError("This file is not a PDF.", 422)
    if len(data) > max_bytes:
        raise GeminiError(
            f"This PDF is larger than {max_bytes // (1024 * 1024)} MB. Compress or split it and try again.",
            413,
        )
    return data


async def convert_pdf(
    gemini: GeminiService, settings: Settings, pdf_bytes: bytes, method: Method = "auto"
) -> PdfToMarkdownResponse:
    local = await asyncio.to_thread(extract_local, pdf_bytes, max_pages=settings.pdf_max_pages)

    if method == "text":
        notes = [f"Read as exact text from the PDF ({local.pages} page(s))."]
        if not local.usable:
            notes.append(f"Warning: {local.reason} The result may be incomplete. Try \"Re-read with AI\".")
        return PdfToMarkdownResponse(markdown=local.markdown, method="text", pages=local.pages, notes=notes)

    if method == "auto" and local.usable:
        return PdfToMarkdownResponse(
            markdown=local.markdown,
            method="text",
            pages=local.pages,
            notes=[f"Read as exact text from the PDF ({local.pages} page(s)). No AI was used."],
        )

    markdown, ai_notes = await convert_with_ai(gemini, pdf_bytes, settings)
    lead = (
        f"{local.reason} The pages were read by AI instead - please check numbers and names."
        if method == "auto" and local.reason
        else "The pages were read by AI - please check numbers and names."
    )
    return PdfToMarkdownResponse(markdown=markdown, method="ai", pages=local.pages, notes=[lead, *ai_notes])
