from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from main import app, MAX_BYTES
from resume_parser import parse_profile, safe_url, extract_document

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[1]


def pdf(text=None, pages=1, encrypted=False):
    with pymupdf.open() as document:
        for _ in range(pages):
            page = document.new_page()
            if text:
                page.insert_text((45, 100), text)
        options = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "owner_pw": "owner", "user_pw": "secret"} if encrypted else {}
        return document.tobytes(**options)


def upload(data, name="resume.pdf"):
    return client.post('/api/portfolio', files={"file": (name, data, "application/pdf")})


def test_home_and_assets():
    response = client.get('/')
    assert response.status_code == 200
    assert 'Turn your resume' in response.text
    assert response.headers['cache-control'] == 'no-store'
    assert client.get('/static/app.js').status_code == 200


@pytest.mark.parametrize('filename,name,project', [('maya-patel.pdf','Maya Patel','Campus Compass'), ('arjun-mehta.pdf','Arjun Mehta','Queuewatch')])
def test_samples(filename, name, project):
    response = upload((ROOT / 'samples' / filename).read_bytes())
    assert response.status_code == 200, response.text
    html = response.json()['html']
    assert name in html and project in html
    assert '<style>' in html and '<script' not in html and '/static/' not in html
    assert response.headers['cache-control'] == 'no-store'
    if filename.startswith('maya'):
        assert 'id="experience"' not in html
        assert 'Arjun' not in html
    else:
        assert '32%' in html and '2023 - Present' in html and 'Software Intern' in html


@pytest.mark.parametrize('data,status,message', [
    (b'',422,'empty'), (b'not a pdf',415,'not a PDF'),
    (b'%PDF-1.7\ngarbage',422,'could not be read'),
    (b'a'*(MAX_BYTES+1),413,'5 MiB'),
    (pdf(),422,'selectable text'), (pdf('Hello world'),422,'usable resume'),
    (pdf('Secret',encrypted=True),422,'encrypted'),
    (pdf('Resume',pages=11),422,'10 pages'),
])
def test_validation(data,status,message):
    response = upload(data)
    assert response.status_code == status
    assert message in response.json()['error']


def test_missing_field():
    response = client.post('/api/portfolio')
    assert response.status_code == 422 and 'error' in response.json()


def test_escaping_and_no_sample_fallback():
    response = upload(pdf('Alex Example\nSkills: Python, C++, C#\nProjects\n<script>alert(1)</script>\nBuilt a useful local tool.'))
    assert response.status_code == 200
    html = response.json()['html']
    assert '&lt;script&gt;' in html and '<script>' not in html
    assert 'C++' in html and 'C#' in html
    assert 'Maya' not in html


@pytest.mark.parametrize('value', ['javascript:alert(1)', 'data:text/html,evil', 'file:///etc/passwd', 'https://user:pass@example.com', 'https://example.com/"evil', 'https://example.com/\nattack'])
def test_unsafe_links(value):
    assert safe_url(value) is None


def test_heading_variants_and_conservative_role():
    p = parse_profile(['Neha Rao','Northbridge College','Career Objective','Build useful tools.',
                       'Skills: Python, C++, C#','Skills & Tools','Git','Internships','Example intern',
                       'Academic Projects','Library Tool','Built a searchable index.'])
    assert p['name'] == 'Neha Rao' and p['headline'] is None
    assert p['skills'] == ['Python, C++, C#','Git']
    assert p['experience'] and p['projects'] and p['about']


def test_embedded_project_link():
    p = parse_profile(['Sam Example', 'Projects', 'Library Tool', 'Source code', '', 'Education', 'Example University'], [('Source code','https://github.com/example/tool')])
    assert p['projects'][0]['links'][0]['url'].endswith('/tool')
    assert not p['links']


def test_parallel_isolation():
    def request(name):
        return upload(pdf(f'{name}\nSkills: Python, SQL\nEducation\nFictional University of Technology')).json()['html']
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(request,['Alice Example','Brian Example']))
    assert 'Alice Example' in first and 'Brian Example' not in first
    assert 'Brian Example' in second and 'Alice Example' not in second


def test_two_columns_and_repeated_footer():
    with pymupdf.open() as document:
        for _ in range(2):
            page = document.new_page()
            for point, text in [((40,110),'Skills'),((40,150),'Python, SQL'),((330,110),'Projects'),((330,150),'Campus Tool'),((40,820),'Repeated footer')]:
                page.insert_text(point,text)
        lines, _ = extract_document(document)
    assert lines.index('Python, SQL') < lines.index('Projects')
    assert 'Repeated footer' not in lines


def test_repeated_name_kept_on_first_page():
    with pymupdf.open() as document:
        for _ in range(2):
            page = document.new_page()
            page.insert_text((40,40),'Priya Example')
            page.insert_text((40,120),'Skills: Python, SQL')
        lines, _ = extract_document(document)
    assert lines.count('Priya Example') == 1
    assert parse_profile(lines)['name'] == 'Priya Example'


def test_clear_dates_preserved_and_separated():
    p = parse_profile(['Alex Example','Experience','Engineer, Example Labs | 2023 - Present','Reduced latency by 32%.'])
    entry = p['experience'][0]
    assert entry['date'] == '2023 - Present'
    assert entry['title'] == 'Engineer, Example Labs'
    assert '32%' in entry['lines'][1]


def test_repaired_pdf_rejected():
    damaged = pdf('Alex Example\nSkills: Python, SQL').split(b'xref')[0]
    response = upload(damaged)
    assert response.status_code == 422
    assert any(word in response.json()['error'] for word in ['damaged', 'could not be read'])
