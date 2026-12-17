# Folio

Folio turns one PDF resume into a responsive portfolio. Choose a PDF, preview the result and download a single HTML file that opens offline. All processing runs on one local FastAPI server.

![Folio upload page with the example portfolio](docs/screenshots/upload.png)

## Tech stack

- **Backend:** Python 3.12, FastAPI, Uvicorn and python-multipart
- **Resume parsing:** PyMuPDF for text, line positions, fonts and link annotations, plus local rules in `resume_parser.py`
- **Portfolio generation:** a Jinja2 template with embedded CSS, returned as one standalone HTML file
- **Frontend:** HTML, CSS and vanilla JavaScript, with no build step
- **Tests:** pytest and HTTPX, plus an optional Selenium browser check

## Run locally

Tested with Python 3.12.0 on Windows and 3.12.3 on Ubuntu under WSL. Use Python 3.12 with `venv` and `pip`. On Debian or Ubuntu, make sure the matching `python3-venv` package is installed, which supplies `ensurepip`. Run the commands below from the repository root. The development requirements include the application and pytest dependencies. There is no JavaScript build step.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
.\.venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
```

### macOS and Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). After setup, only the Uvicorn command is needed. Add `--reload` to restart the development server when Python files change. Press Ctrl+C to stop it.

1. Choose or drop a selectable-text PDF of up to **5 MiB and 10 pages**. Generation starts immediately.
2. **Try sample** uploads the bundled [student resume](samples/maya-patel.pdf) through the same API. To see a portfolio with work experience, choose the [second resume](samples/arjun-mehta.pdf). Both are fictional.
3. Use the preview links to move between sections. **Download HTML** saves the complete portfolio. **Start over** clears the result and lets you select another file.

## Generated portfolio

Each portfolio opens with a header card that holds the name, headline, location and contact buttons, with links to every section present. The rest of the resume follows as cards:

- **Projects** are numbered cards. A technology line such as `Tech: Python, FastAPI, SQLite` becomes a row of tags, bullets become a list, and project links become buttons.
- **Skills** keep the resume's own categories. A line like `Languages: Python, SQL` becomes a label with a chip for each skill.
- **Education, experience and achievements** show dates as labels. Numbers in descriptions, such as `78.6%`, `6.3M` or `200/200`, are set in bold. No text is added or reworded.

On devices with a mouse or trackpad, cards lift with a gradient border, and chips and buttons fill with a blue-to-violet gradient on hover. Hover effects are off on touch screens, and all motion stops when the system asks for reduced motion. All styling is CSS embedded in the file. It uses no scripts, image files or web fonts.

The two screenshots below show the same downloaded HTML file from **Try sample**, opened offline in Chrome.

### Desktop

![Desktop portfolio with projects, skills, education and achievements](docs/screenshots/portfolio-desktop.png)

### Mobile

<img src="docs/screenshots/portfolio-mobile.png" width="390" alt="Single-column mobile view of the same student portfolio">

## How it works

- [FastAPI](main.py) accepts the multipart upload with `python-multipart`, reads at most 5 MiB plus one byte from the uploaded file, checks the PDF signature and opens the document with PyMuPDF. It rejects encrypted, damaged and over-limit documents before extracting text.
- [The parser](resume_parser.py) reads text, line coordinates, font changes and link annotations. It filters repeated page edges, separates clearly divided columns and recognizes whole-line headings and selected inline skills labels. Bullets, dates and font changes help group descriptions with their entries. Link coordinates distinguish projects that use the same caption.
- Lines that wrap at the right margin are joined back into one sentence or bullet. Icon-font glyphs, such as the envelope and phone icons in LaTeX templates, are ignored. A date on its own line becomes the entry's date. Link captions like `[GitHub]` are removed from the text and kept as buttons.
- [The Jinja2 template](templates/portfolio.html) escapes resume text and omits missing sections and their navigation. Two filters in [main.py](main.py) bold numbers in descriptions and split skill lines into category and items, both after escaping. The template embeds [local CSS](static/portfolio.css). The generated file needs no scripts, web fonts or server to display its content.
- [Vanilla JavaScript](static/app.js) uses the same HTML Blob for the sandboxed preview and the download. Internal anchors work offline. Following an external web link still requires a connection.

### Data and retention

The parser uses local rules and makes no external API calls, so it needs no API key. Each upload produces a response within one request. There are no saved accounts or profiles, so no database is needed.

The upload framework may spool file data to temporary storage. The server closes the upload and PDF after processing and does not keep a permanent copy. The public landing page uses a cached synthetic example. Personal responses use `Cache-Control: no-store`. Application code does not log resume content, and the commands above disable access logging.

The browser holds the preview until reset or navigation and can keep a failed selection for retry. **Start over** cancels a pending browser request, clears the selected file and revokes the download URL. Files already downloaded remain on the user's device.

### Parsing limits

Scans with no selectable text are rejected. Folio has no OCR. For a mixed document, only the existing text layer can be read. Exporting directly from a document editor usually gives a better result.

Single-column resumes work best. The parser can separate two columns when headings on each side reveal a clear gap. Tables, overlapping columns, unusual fonts and dense entries without clear headings can cause missed or misgrouped information. URL wrapping is handled only for certain breaks. The app requires at least 40 letters and one recognized, populated section.

## API

`GET /` serves the upload page. `POST /api/portfolio` accepts multipart field `file`. With the server running, open a second terminal in the project root.

**Windows PowerShell**

```powershell
curl.exe -fsS -F "file=@samples/maya-patel.pdf;type=application/pdf" http://127.0.0.1:8000/api/portfolio
```

**macOS and Linux**

```sh
curl -fsS -F "file=@samples/maya-patel.pdf;type=application/pdf" http://127.0.0.1:8000/api/portfolio
```

A successful response is HTTP 200 with the full document in the JSON field `html`. Errors have a JSON field named `error`. Omit the `-f` option to inspect an error response with curl.

| HTTP status | Meaning |
| --- | --- |
| 400 | Malformed request |
| 413 | File exceeds 5 MiB |
| 415 | File content lacks a PDF signature |
| 422 | Missing or empty file, unreadable or encrypted PDF, more than 10 pages, or insufficient usable resume text |
| 500 | Unexpected generation failure |

## Verification

The tests create a temporary local server on a free port when needed. They run independently of the development server.

**Windows PowerShell**

```powershell
.\.venv\Scripts\python -m pytest --disable-plugin-autoload -q --tb=short
```

**macOS and Linux**

```sh
.venv/bin/python -m pytest --disable-plugin-autoload -q --tb=short
```

All 55 tests passed on Windows (Python 3.12.0) and Ubuntu under WSL (Python 3.12.3). The suite covers upload validation, recovery, escaping, links, section grouping and isolation between requests. [Fresh synthetic PDFs](tests/qa_pdfs.py) provide independent input for the [live HTTP tests](tests/test_portfolios.py). The installed Starlette test client emits one non-failing deprecation warning about httpx.

### Optional browser checks

Install Chrome and a compatible ChromeDriver. Replace the driver path below with the path to your executable. Selenium is only needed for this optional check.

**Windows PowerShell**

```powershell
.\.venv\Scripts\python -m pip install -r requirements-browser.txt
.\.venv\Scripts\python tools/browser_check.py --driver "C:/path/to/chromedriver.exe"
```

**macOS and Linux**

```sh
.venv/bin/python -m pip install -r requirements-browser.txt
.venv/bin/python tools/browser_check.py --driver /path/to/chromedriver
```

[The browser check](tools/browser_check.py) passed in headless Chrome 159 on Windows. It exercises uploads, retry, cancellation, keyboard controls, links and layout at 360, 768 and 1440 CSS pixels. It compares downloads with API responses, stops its server and opens the files offline. It refreshes [QA screenshots](screenshots/qa) separately from the three screenshots in this README. The mobile views use emulated viewport sizes.

To reproduce the README images, capture the upload page at 1440 px, choose **Try sample**, then **Download HTML**. Open the downloaded file locally and take full-page screenshots at 1440 px and 390 px. Keep the pointer off the page so no hover state is captured.
