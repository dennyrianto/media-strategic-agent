"""Routes for the standalone "PDF to Markdown" tool (not part of the 6 steps)."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .config import Settings, get_settings
from .gemini import GeminiService
from .pdf_convert import (
    PdfToMarkdownRequest,
    PdfToMarkdownResponse,
    convert_pdf,
    decode_pdf,
)
from .routes import get_gemini, rate_limit

router = APIRouter(prefix="/api", dependencies=[Depends(rate_limit)])


@router.post("/convert/pdf-to-md", response_model=PdfToMarkdownResponse, response_model_by_alias=True)
async def pdf_to_markdown(
    body: PdfToMarkdownRequest,
    gemini: GeminiService = Depends(get_gemini),
    settings: Settings = Depends(get_settings),
) -> PdfToMarkdownResponse:
    pdf_bytes = decode_pdf(body.file_base64, max_bytes=settings.pdf_max_bytes)
    return await convert_pdf(gemini, settings, pdf_bytes, body.method)
