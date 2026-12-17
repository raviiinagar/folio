"""Expected facts and fresh PDF layouts for API and browser checks. No bundled assets."""
import pymupdf

# Each project and job owns its data even when labels or dates overlap.
STUDENT = "Ira D'Souza"
SKILLS = ("C++", "C#", "Node.js", "Python")
COURSE = "BSc Computing, Flint & Reed College"
LABS = {
    "Shelf Signal": ["Tracked 48 books across three shelves.", "Added offline lookup."],
    "Tone Map": ["Converted pitch readings into colour."],
}
AUTHOR = "Anne Louise O'Neill de la Fontaine-Winterbourne"
EMAIL = "anne.qa@example.org"
JOBS = {
    "Data Intern, Tide & Loom": ("May 2023 - Dec 2023", "Indexed 900 records."),
    "Engineer, Moss Workshop": ("Sep 2023 - Apr 2025", "Cut render time by 18%."),
    "Analyst, Opal Cooperative": ("Jan 2025 - Present", "Audited 31 reports."),
}
PROJECTS = {
    "Ink & Clay": ("Matched 56 pigment samples.", "https://example.org/ink?view=1&ref=cv"),
    "Ridge Atlas": ("Mapped 14 walking trails.", "https://example.org/maps/ridge"),
}
CERT = "Stream Processing Fundamentals"
AWARD = "Runner-up, Open Terrain Challenge"
SIDEBAR = ("Elixir", "Zig", "Rust")
LONG_NAME = "Valentina O'Connor-Winterbourne"
LONG_URL = "https://example.org/field/" + "a1b2" * 18 + "?a=one&b=two"
LITERAL = '<script>alert(7)</script> & <img src=x onerror="alert(8)">'
UNSAFE = ("javascript:alert(9)", "data:text/html,hello", "file:///tmp/file", "https://user:pw@example.org")


def line(page, y, text, *, x=42, bold=False, size=11, uri=None):
    font = "hebo" if bold else "helv"
    width = pymupdf.get_text_length(text, fontname=font, fontsize=size)
    assert x + width < page.rect.width, text
    page.insert_text((x, y), text, fontname=font, fontsize=size)
    if uri:
        area = pymupdf.Rect(x - 1, y - size - 2, x + width + 1, y + 3)
        page.insert_link({"kind": pymupdf.LINK_URI, "from": area, "uri": uri})


def sparse(*, compact=False):
    with pymupdf.open() as doc:
        p = doc.new_page()
        line(p, 44, STUDENT, bold=True, size=18)
        line(p, 95, "Education", bold=True)
        line(p, 119, COURSE + " | 2023 - 2027")
        line(p, 174, "Academic Projects", bold=True)
        y = 204
        for title, bullets in LABS.items():
            line(p, y, title, bold=True)
            for detail in bullets:
                y += 14 if compact else 23
                line(p, y, "- " + detail, x=54)
            y += 14 if compact else 42
        line(p, y + 20, "Skills: " + ", ".join(SKILLS))
        return doc.tobytes()


def full(contact_url=None):
    with pymupdf.open() as doc:
        for n in (1, 2):
            p = doc.new_page()
            line(p, 32, AUTHOR, bold=True, size=16)
            line(p, 53, EMAIL)
            line(p, 820, "Private copy")
            line(p, 805, f"Page {n} of 2")
            if n == 1:
                line(p, 84, "Software Engineer")
                if contact_url:
                    line(p, 101, "Portfolio", uri=contact_url)
                line(p, 130, "Summary", bold=True)
                line(p, 152, "I build search tools for small archives.")
                line(p, 214, "Internships", bold=True)
                for i, (title, (dates, result)) in enumerate(JOBS.items()):
                    y = 240 + i * 104
                    if i == 1:
                        line(p, y - 28, "Work Experience", bold=True)
                    line(p, y, title + " | " + dates, bold=True)
                    line(p, y + 24, "- " + result)
                line(p, 548, "Skills & Tools: SQL, Go, Git")
                line(p, 596, "Professional Skills: Technical writing, Mentoring")
                line(p, 660, "Education")
                line(p, 684, "BEng Software Engineering | 2019 - 2023")
            else:
                line(p, 110, "Selected Projects", bold=True)
                for i, (title, (detail, url)) in enumerate(PROJECTS.items()):
                    y = 140 + i * 92
                    line(p, y, title, bold=True)
                    line(p, y + 15, detail)
                    line(p, y + 30, "View source", uri=url)
                line(p, 380, "Achievements")
                line(p, 404, AWARD)
                line(p, 476, "Certifications")
                line(p, 500, CERT)
        return doc.tobytes()


def columns():
    with pymupdf.open() as doc:
        p = doc.new_page()
        line(p, 46, LONG_NAME, size=17, bold=True)
        left = ("Skills & Tools", *SIDEBAR, "Education", "BSc Physics")
        right = ("Academic Projects", "Wave & Wind", "- Plotted tides.", "Sky Survey",
                 "- Counted twelve stars.", LONG_URL)
        for i, (a, b) in enumerate(zip(left, right)):
            y = 106 + i * 32
            line(p, y, a, bold=i in (0, 4))
            line(p, y, b, x=222, bold=i in (0, 1, 3), size=6 if i == 5 else 11)
        return doc.tobytes()


def markup():
    with pymupdf.open() as doc:
        p = doc.new_page()
        line(p, 40, STUDENT)
        line(p, 86, "Projects")
        line(p, 110, "Text & Tags")
        line(p, 125, LITERAL)
        for i, uri in enumerate(UNSAFE):
            line(p, 150 + i * 20, f"Example {i}", uri=uri)
        return doc.tobytes()


def invalid(kind):
    if kind == "renamed":
        return b"Plain text masquerading as a PDF"
    if kind == "empty":
        return b""
    if kind == "corrupt":
        return sparse()[:90]
    if kind == "oversized":
        return sparse().ljust(5 * 1024 * 1024 + 1, b" ")
    with pymupdf.open() as doc:
        p = doc.new_page()
        if kind == "scan":
            with pymupdf.open(stream=sparse(), filetype="pdf") as src:
                p.insert_image(p.rect, pixmap=src[0].get_pixmap())
            return doc.tobytes(deflate=True)
        line(p, 64, "Skills: Data analysis, documentation, unit testing")
        if kind == "protected":
            return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256,
                               owner_pw="owner-test", user_pw="reader-test")
        assert kind == "pages"
        for _ in range(10):
            doc.new_page()
        return doc.tobytes()
