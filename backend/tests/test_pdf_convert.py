"""PDF -> Markdown tool: exact-text path, scanned/AI fallback, limits and errors."""
import base64
import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app import pdf_convert
from app.config import Settings, get_settings
from app.main import create_app
from app.routes import _hits, get_gemini

URL = "/api/convert/pdf-to-md"


# ---- sample PDFs ---------------------------------------------------------
def text_pdf(pages: int = 2) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for n in range(1, pages + 1):
        c.setFont("Helvetica-Bold", 22)
        c.drawString(60, 780, f"Campaign Brief Part {n}")
        c.setFont("Helvetica", 11)
        c.drawString(60, 740, "Acme wants to grow awareness of its new sunscreen among Gen Z in Indonesia.")
        c.drawString(60, 725, "The budget is IDR 50 billion for the whole year.")
        c.drawString(60, 690, "\u2022 Reach 15M people on TikTok and YouTube")
        c.drawString(60, 675, "\u2022 Lift brand consideration by 10 points")
        c.drawString(60, 640, "Channel")
        c.drawString(200, 640, "Budget")
        c.drawString(60, 625, "Digital")
        c.drawString(200, 625, "35%")
        c.line(55, 652, 300, 652)
        c.line(55, 635, 300, 635)
        c.line(55, 618, 300, 618)
        c.line(55, 652, 55, 618)
        c.line(190, 652, 190, 618)
        c.line(300, 652, 300, 618)
        c.showPage()
    c.save()
    return buf.getvalue()


def scanned_pdf(pages: int = 2) -> bytes:
    """A PDF whose pages are pictures only (no selectable text), like a scan."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    for n in range(pages):
        img = Image.new("RGB", (800, 1100), "white")
        ImageDraw.Draw(img).text((50, 80), f"Slide {n + 1}: Target audience Gen Z", fill="black")
        c.drawImage(ImageReader(img), 0, 0, width=A4[0], height=A4[1])
        c.showPage()
    c.save()
    return buf.getvalue()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


# ---- fake Gemini ---------------------------------------------------------
class FakeAI:
    def __init__(self):
        self.calls = []
        self.text = "<!-- Page 1 -->\n\n# Slide 1\n\n- Target audience Gen Z"
        self.finish = "STOP"

    async def _generate(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            text=self.text, candidates=[SimpleNamespace(finish_reason=self.finish)]
        )


@pytest.fixture
def ai():
    return FakeAI()


@pytest.fixture
def make_client(ai):
    def _make(**overrides):
        _hits.clear()
        settings = Settings(**overrides)
        app = create_app(settings)
        app.dependency_overrides[get_gemini] = lambda: ai
        app.dependency_overrides[get_settings] = lambda: settings
        return TestClient(app)

    return _make


@pytest.fixture
def client(make_client):
    return make_client()


def post(client, data: bytes, **extra):
    return client.post(URL, json={"fileBase64": b64(data), **extra})


# ---- exact text path -----------------------------------------------------
def test_text_pdf_uses_exact_text_without_ai(client, ai):
    r = post(client, text_pdf(2))
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"markdown", "method", "pages", "notes"}
    assert body["method"] == "text" and body["pages"] == 2
    assert ai.calls == []
    md = body["markdown"]
    assert "<!-- Page 1 -->" in md and "<!-- Page 2 -->" in md
    assert "# Campaign Brief Part 1" in md
    assert "IDR 50 billion" in md
    assert "- Reach 15M people on TikTok and YouTube\n- Lift brand consideration by 10 points" in md
    assert "| Channel | Budget |" in md and "| Digital | 35% |" in md
    assert "No AI was used" in body["notes"][0]


def test_text_pdf_paragraph_lines_are_joined(client):
    md = post(client, text_pdf(1)).json()["markdown"]
    assert "sunscreen among Gen Z in Indonesia. The budget is IDR 50 billion" in md


# ---- scanned / AI path ---------------------------------------------------
def test_scanned_pdf_falls_back_to_ai(client, ai):
    r = post(client, scanned_pdf(2))
    body = r.json()
    assert r.status_code == 200 and body["method"] == "ai" and body["pages"] == 2
    assert "# Slide 1" in body["markdown"]
    assert len(ai.calls) == 1
    call = ai.calls[0]
    assert call["contents"][0].inline_data.mime_type == "application/pdf"
    assert "Do NOT summarize" in call["contents"][1].text
    assert call["config"].temperature == 0.0
    assert "little or no selectable text" in body["notes"][0]


def test_force_ai_on_text_pdf(client, ai):
    body = post(client, text_pdf(1), method="ai").json()
    assert body["method"] == "ai" and len(ai.calls) == 1
    assert "read by AI" in body["notes"][0]


def test_force_text_on_scanned_pdf_warns_and_skips_ai(client, ai):
    body = post(client, scanned_pdf(1), method="text").json()
    assert body["method"] == "text" and ai.calls == []
    assert any(n.startswith("Warning:") for n in body["notes"])


def test_ai_output_fence_is_stripped(client, ai):
    ai.text = "```markdown\n# Title\n\n- a\n```"
    assert post(client, scanned_pdf(1)).json()["markdown"] == "# Title\n\n- a"


def test_ai_truncation_adds_note(client, ai):
    ai.finish = "FinishReason.MAX_TOKENS"
    notes = post(client, scanned_pdf(1)).json()["notes"]
    assert any("length limit" in n for n in notes)


def test_ai_empty_output_is_an_error(client, ai):
    ai.text = "  "
    r = post(client, scanned_pdf(1))
    assert r.status_code == 502 and "no text" in r.json()["error"]


def test_garbled_text_triggers_ai(monkeypatch, client, ai):
    monkeypatch.setattr(pdf_convert, "_page_to_markdown", lambda page: ("(cid:12)" * 50, 400))
    body = post(client, text_pdf(1)).json()
    assert body["method"] == "ai" and "garbled" in body["notes"][0]


# ---- limits and errors (always {"error": ...}) ---------------------------
def test_not_a_pdf(client):
    r = post(client, b"hello world")
    assert r.status_code == 422 and r.json() == {"error": "This file is not a PDF."}


def test_corrupt_pdf(client):
    r = post(client, b"%PDF-1.4 this is not really a pdf")
    assert r.status_code == 422 and "damaged" in r.json()["error"]


def test_too_many_pages(make_client):
    r = post(make_client(pdf_max_pages=2), text_pdf(3))
    assert r.status_code == 413 and "limit is 2" in r.json()["error"]


def test_too_large(make_client):
    r = post(make_client(pdf_max_bytes=1000), text_pdf(1))
    assert r.status_code == 413 and "larger than" in r.json()["error"]


def test_bad_method_is_rejected(client):
    r = post(client, text_pdf(1), method="magic")
    assert r.status_code == 422 and "error" in r.json()


def test_data_uri_prefix_is_accepted(client):
    r = client.post(URL, json={"fileBase64": "data:application/pdf;base64," + b64(text_pdf(1))})
    assert r.status_code == 200


def test_does_not_touch_other_routes(client):
    assert client.get("/api/health").status_code == 200


def test_bullet_detection():
    from app.pdf_convert import _line_text

    assert _line_text("\u2022 Reach 15M") == "- Reach 15M"
    assert _line_text("(cid:127) Reach 15M") == "- Reach 15M"
    assert _line_text("- Reach 15M") == "- Reach 15M"
    assert _line_text("-5% vs last year") == "-5% vs last year"  # not a bullet
    assert _line_text("*Note") == "*Note"
