"""Check what visitors can read and click in the actual multipart response."""
from xml.etree import ElementTree as ET

import httpx
import pymupdf
import pytest

from resume_parser import clean, parse_profile
from tests import qa_pdfs as q
from tests.qa_server import local_server


@pytest.fixture(scope="module")
def client():
    with local_server() as url, httpx.Client(base_url=url, trust_env=False) as session:
        yield session


def post(client, data):
    # Intentionally reuse the same file name and declared type across all content.
    response = client.post("/api/portfolio", files={"file": ("upload.pdf", data, "application/pdf")})
    assert response.headers["cache-control"] == "no-store"
    return response


def render(client, data):
    response = post(client, data)
    assert response.status_code == 200, response.text[:200]
    html = response.json()["html"]
    return ET.fromstring(html[html.index("<main"):html.index("</main>") + len("</main>")])


def visible(node):
    assert node is not None, "Missing portfolio element"
    # Inline tags such as <strong> add no visible space; block layout already has whitespace.
    return " ".join("".join(node.itertext()).split())


def articles(root, section):
    entries = root.findall(f"./section[@id='{section}']//article")
    titles = [visible(e.find(".//h3")) for e in entries]
    assert len(titles) == len(set(titles)), titles
    return dict(zip(titles, entries))


def test_fresher_facts(client):
    root = render(client, q.sparse())
    assert root.findtext("./header/h1") == q.STUDENT
    assert root.find("./header/p") is None
    assert q.COURSE in visible(root)
    sections = {s.get("id") for s in root.findall("section")}
    assert sections == {"education", "projects", "skills"}
    nav = root.findall(".//nav/a")
    assert sorted(a.get("href") for a in nav) == sorted("#" + s for s in sections)
    assert all(visible(a) for a in nav)
    chips = root.findall("./section[@id='skills']//li")
    assert [visible(chip) for chip in chips] == list(q.SKILLS)
    # No extra hero text or sample projects from the upload page.
    assert visible(root.find("header")).endswith(q.STUDENT)
    assert set(articles(root, "projects")) == set(q.LABS)
    assert not root.findall(".//a[@target]") and not root.findall(".//a[@href='']")
    assert set(articles(root, "education")) == {q.COURSE}
    assert root.find("./header/div[@class='contact']") is None


@pytest.mark.parametrize("compact", [False, True])
def test_detached_bullets(client, compact):
    projects = articles(render(client, q.sparse(compact=compact)), "projects")
    assert set(projects) == set(q.LABS)
    for title, details in q.LABS.items():
        for detail in details:
            assert detail in visible(projects[title])
            assert sum(detail in visible(e) for e in projects.values()) == 1


def test_jobs_keep_overlapping_dates_and_metrics(client):
    jobs = articles(render(client, q.full()), "experience")
    assert set(jobs) == set(q.JOBS)
    for title, (dates, detail) in q.JOBS.items():
        assert dates in visible(jobs[title]) and detail in visible(jobs[title])
        for fact in (dates, detail):
            assert sum(visible(e).count(fact) for e in jobs.values()) == 1


def test_same_label_different_projects(client):
    root = render(client, q.full())
    projects = articles(root, "projects")
    assert set(projects) == set(q.PROJECTS)
    for title, (detail, url) in q.PROJECTS.items():
        article = projects[title]
        assert detail in visible(article)
        assert [a.get("href") for a in article.iter("a")] == [url]
        assert visible(article).count("View source") == 1
        assert len(root.findall(f".//a[@href='{url}']")) == 1


def test_linked_project_titles_are_separate(client):
    with pymupdf.open() as doc:
        page = doc.new_page()
        q.line(page, 60, "Projects")
        for i, (title, (description, url)) in enumerate(q.PROJECTS.items()):
            q.line(page, 100 + 64 * i, title, bold=True, uri=url)
            q.line(page, 114 + 64 * i, "- " + description)
        projects = articles(render(client, doc.tobytes()), "projects")
    assert set(projects) == set(q.PROJECTS)
    for title, (detail, url) in q.PROJECTS.items():
        assert visible(projects[title]).count(title) == 1
        assert detail in visible(projects[title])
        assert [a.get("href") for a in projects[title].iter("a")] == [url]


def test_two_page_identity_and_shuffled_sections(client):
    root = render(client, q.full())
    assert root.findtext("./header/h1") == q.AUTHOR
    assert root.findtext("./header/p[@class='headline']") == "Software Engineer"
    for value in (q.AUTHOR, q.EMAIL, q.AWARD, q.CERT):
        assert visible(root).count(value) == 1
    assert "Private copy" not in visible(root) and "Page " not in visible(root)
    assert root.find(f".//a[@href='mailto:{q.EMAIL}']") is not None
    for section, value in (("certifications", q.CERT), ("achievements", q.AWARD),
                           ("professional_skills", "Mentoring"), ("about", "small archives.")):
        assert value in visible(root.find(f"./section[@id='{section}']"))


def test_contact_caption_only_rendered_once(client):
    url = "https://example.org/portfolio"
    header = render(client, q.full(url)).find("header")
    assert header.find(f".//a[@href='{url}']") is not None
    assert visible(header).count("Portfolio") == 1


def test_asymmetric_columns(client):
    root = render(client, q.columns())
    assert root.findtext("./header/h1") == q.LONG_NAME
    skills = visible(root.find("./section[@id='skills']"))
    projects = articles(root, "projects")
    assert all(s in skills and s not in visible(root.find("./section[@id='projects']")) for s in q.SIDEBAR)
    assert set(projects) == {"Wave & Wind", "Sky Survey"}
    assert "Plotted tides." in visible(projects["Wave & Wind"])
    assert "Counted twelve stars." in visible(projects["Sky Survey"])
    assert [a.get("href") for a in projects["Sky Survey"].iter("a")] == [q.LONG_URL]
    assert "BSc Physics" in visible(root.find("./section[@id='education']"))


def test_literal_text_and_rejected_annotations(client):
    root = render(client, q.markup())
    assert q.LITERAL in visible(root)
    assert not root.findall(".//script") and not root.findall(".//img")
    assert all(a.get("href").startswith("#") for a in root.iter("a"))


@pytest.mark.parametrize("kind,status,reason", [
    ("renamed", 415, "not a PDF"), ("empty", 422, "empty"), ("corrupt", 422, "PDF"),
    ("protected", 422, "encrypted"), ("scan", 422, "selectable text"),
    ("oversized", 413, "5 MiB"), ("pages", 422, "10 pages"),
])
def test_reject_then_recover(client, kind, status, reason):
    response = post(client, q.invalid(kind))
    assert response.status_code == status
    assert set(response.json()) == {"error"} and reason in response.json()["error"]
    assert render(client, q.sparse()).findtext("./header/h1") == q.STUDENT


def test_sequential_same_filename(client):
    first = render(client, q.full())
    second = render(client, q.sparse())
    assert q.EMAIL in visible(first) and q.STUDENT in visible(second)
    output = visible(second) + " ".join(a.get("href") for a in second.iter("a"))
    for personal in (q.EMAIL, q.AUTHOR, q.CERT, q.AWARD, *q.PROJECTS, *q.JOBS):
        assert personal not in output
    assert all(url not in output for _, url in q.PROJECTS.values())


@pytest.mark.parametrize("bullet", ["●", "◦", "■"])
def test_office_bullets(bullet):
    assert clean(f"{bullet}  Built x") == "• Built x"


def test_standalone_project_sentences(client):
    expected = {"ShopLite": "Built a storefront with checkout.",
                "DocuSense": "Document search over 10k files."}
    with pymupdf.open() as doc:
        page = doc.new_page()
        q.line(page, 60, "Projects", bold=True)
        for i, (title, sentence) in enumerate(expected.items()):
            q.line(page, 100 + 62 * i, title, bold=True)
            q.line(page, 125 + 62 * i, sentence)
        root = render(client, doc.tobytes())
    projects = articles(root, "projects")
    assert set(projects) == set(expected)
    for title, sentence in expected.items():
        assert sentence in visible(projects[title])
        assert visible(root).count(sentence) == 1


def test_mixed_font_project_title(client):
    with pymupdf.open() as doc:
        page = doc.new_page()
        q.line(page, 60, "Projects", bold=True)
        q.line(page, 100, "ShopLite", bold=True)
        q.line(page, 114, "Built a storefront with checkout.")
        q.line(page, 128, "DocuSense", bold=True)
        end = 42 + pymupdf.get_text_length("DocuSense", fontname="hebo", fontsize=11)
        q.line(page, 128, " / Python", x=end)
        q.line(page, 142, "Document search over 10k files.")
        projects = articles(render(client, doc.tobytes()), "projects")
    assert list(projects) == ["ShopLite", "DocuSense / Python"]


def test_company_abbreviations_do_not_merge_employers():
    titles = ["Software Intern, Alpha Systems Pvt. Ltd.", "Data Intern, Beta Analytics Inc."]
    profile = parse_profile(["Experience", titles[0], "", titles[1]])
    assert [e["title"] for e in profile["experience"]] == titles


def test_project_technologies_are_not_a_skills_heading():
    profile = parse_profile(["Neha Rao", "Projects", "Library Tool", "Technologies: React, Node",
                             "Built search.", "", "Inventory App", "Built stock alerts."])
    assert [e["title"] for e in profile["projects"]] == ["Library Tool", "Inventory App"]
    assert "Technologies: React, Node" in profile["projects"][0]["lines"]
    assert profile["skills"] == []


def test_campus_heading_separates_achievements_and_activities(client):
    lines = ["Achievements", "Rank 312 in CodeSprint.", "Positions of Responsibility",
             "Coordinator, Coding Club."]
    profile = parse_profile(lines)
    assert [e["title"] for e in profile["achievements"]] == [lines[1]]
    assert [e["title"] for e in profile["activities"]] == [lines[3]]
    with pymupdf.open() as doc:
        page = doc.new_page()
        for i, line in enumerate(lines):
            q.line(page, 60 + 24 * i, line)
        root = render(client, doc.tobytes())
    assert list(articles(root, "achievements")) == [lines[1]]
    assert list(articles(root, "activities")) == [lines[3]]
    assert root.find(".//nav/a[@href='#activities']") is not None


def test_activities_alone_are_usable(client):
    with pymupdf.open() as doc:
        page = doc.new_page()
        q.line(page, 60, "Volunteering")
        q.line(page, 90, "Coordinated the campus mathematics workshop.")
        root = render(client, doc.tobytes())
    assert [s.get("id") for s in root.findall("section")] == ["activities"]


def test_wrapped_project_url():
    profile = parse_profile(["Sam Example", "Projects", "Demo",
                             "Live at https://example.org/projects/very-long-", "name/demo"])
    assert profile["projects"][0]["links"][0]["url"] == "https://example.org/projects/very-long-name/demo"


def test_complete_url_does_not_absorb_next_heading():
    profile = parse_profile(["Sam Example", "https://example.org/", "Education", "Example College"])
    assert profile["links"][0]["url"] == "https://example.org/"
    assert profile["education"][0]["title"] == "Example College"
