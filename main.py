import re
from functools import cache
from pathlib import Path

import pymupdf
from fastapi import FastAPI, File, UploadFile, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup, escape
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException

from resume_parser import MAX_PAGES, extract_document, parse_profile

BASE = Path(__file__).resolve().parent
MAX_BYTES = 5 * 1024 * 1024
app = FastAPI(title="Folio", docs_url=None, redoc_url=None)
env = Environment(loader=FileSystemLoader(BASE / "templates"), autoescape=select_autoescape(["html"]))
# Results such as "78.6%", "6.3M", "190+", "12s" or "200/200", already present in the resume text.
METRIC = re.compile(r"(?<![\w./#&;-])(?:[~∼]?\d[\d,]*(?:\.\d+)?(?:%|\+|[KMB]\b|k\b|x\b|ms\b|s\b)"
                    r"|\d{1,3}(?:,\d{3})+\b|\d+/\d+(?![\d/]))")


def emphasize(text):
    """Escape resume text, then bold the measurable results it already contains."""
    return Markup(METRIC.sub(lambda m: f"<strong>{m.group()}</strong>", str(escape(text))))


def skill_groups(lines):
    """"Languages: Python, SQL" becomes ("Languages", ["Python", "SQL"]) for chip rendering."""
    groups = []
    for line in lines:
        label, colon, rest = line.partition(":")
        if not (colon and rest.strip() and len(label) <= 40):
            label, rest = "", line
        items = [x.strip(" .") for x in re.split(r"[,;](?![^()]*\))", rest) if x.strip(" .")]
        groups.append((label.strip(), items))
    return groups


env.filters["emphasize"] = emphasize
env.filters["skill_groups"] = skill_groups
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/samples", StaticFiles(directory=BASE / "samples"), name="samples")


@app.middleware("http")
async def privacy_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-src 'self' blob:; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    return response


def error(message, status):
    return JSONResponse({"error": message}, status_code=status)


@app.exception_handler(RequestValidationError)
async def invalid_form(request, exc):
    return error('Choose a PDF using the multipart field "file".', 422)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error("Request could not be read. Choose a PDF and try again." if exc.status_code == 400 else "This resource is unavailable.", exc.status_code)


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return error("The portfolio could not be generated. Please try again with a freshly exported PDF.", 500)


@app.get("/", response_class=HTMLResponse)
@cache
def index():
    # Cache only the public landing page. The example and button share a bundled PDF.
    example, filename = None, None
    for path in sorted((BASE / "samples").glob("*.pdf")):
        with pymupdf.open(path) as document:
            example = parse_profile(*extract_document(document))
        filename = path.name
        if not example["experience"]:
            break
    return env.get_template("index.html").render(example=example, filename=filename)


def generate(data):
    if not data.startswith(b"%PDF-"):
        return error("This file is not a PDF. Export your resume as a PDF and try again.", 415)
    try:
        with pymupdf.open(stream=data, filetype="pdf") as document:
            if document.needs_pass or document.is_encrypted:
                return error("This PDF is encrypted. Export an unlocked copy and try again.", 422)
            if document.is_repaired:
                return error("This PDF is damaged. Re-export it from the original document.", 422)
            if len(document) > MAX_PAGES:
                return error("Your PDF exceeds 10 pages. Upload a resume with 10 pages or fewer.", 422)
            lines, embedded = extract_document(document)
    except Exception:
        return error("This PDF could not be read. Re-export it from the original document.", 422)
    text = " ".join(lines)
    if not text.strip():
        return error("No selectable text was found. Upload a text-based PDF; scanned images are not supported.", 422)
    profile = parse_profile(lines, embedded)
    sections = ("about", "education", "skills", "experience", "projects", "certifications",
                "achievements", "activities", "professional_skills")
    if sum(c.isalpha() for c in text) < 40 or not any(profile[k] for k in sections):
        return error("We could not identify usable resume sections. Export a text-based resume with headings such as Education, Skills or Projects.", 422)
    html = env.get_template("portfolio.html").render(p=profile, css=(BASE / "static/portfolio.css").read_text(encoding="utf-8"))
    return JSONResponse({"html": html})


@app.post("/api/portfolio")
async def portfolio(file: UploadFile = File(...)):
    try:
        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return error("Your PDF exceeds 5 MiB. Compress it or export a smaller copy.", 413)
        if not data:
            return error("This file is empty. Choose your PDF resume and try again.", 422)
        return await run_in_threadpool(generate, data)
    finally:
        await file.close()
