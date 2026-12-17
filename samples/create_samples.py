"""Rebuild bundled fictional, selectable-text PDFs: python samples/create_samples.py."""
from pathlib import Path
import pymupdf

HERE = Path(__file__).resolve().parent
SAMPLES = {
    "maya-patel.pdf": [
        "Maya Patel\nSoftware Developer\nmaya.patel@example.com | github.com/maya-patel-example",
        "Summary\nComputer science student building accessible tools for campus life.",
        "Academic Projects",
        "Campus Compass\nPython, FastAPI, SQLite\nA searchable campus guide with accessible routes and saved places.\nTested route discovery with 24 synthetic campus locations.",
        "Study Circle\nJavaScript, HTML, CSS\nA study group planner with timetable conflict detection.",
        "Technical Skills\nPython, JavaScript, SQL, Git",
        "Education\nB.Tech in Computer Science | 2023 - 2027\nNorthbridge Institute of Technology (fictional)\nCoursework: Data Structures, Databases, Computer Networks",
        "Achievements\nFinalist, Fictional Campus Buildathon 2025",
    ],
    "arjun-mehta.pdf": [
        "Arjun Mehta\nBackend Engineer\narjun.mehta@example.com | +1 202 555 0146\nhttps://github.com/arjun-mehta-example",
        "Professional Summary\nBackend engineer working on reliable APIs and practical observability.",
        "Work Experience",
        "Backend Engineer, Example Harbor Labs | 2023 - Present\nBuilt Python APIs for internal scheduling tools.\nReduced median query latency by 32% using indexed lookups.",
        "Software Intern, Fictional Maple Systems | May 2022 - July 2022\nAdded integration checks for REST endpoints and documented API contracts.",
        "Selected Projects",
        "Queuewatch\nA service health dashboard with queue depth and retry reporting.\nPython, PostgreSQL, Docker\nhttps://github.com/arjun-mehta-example/queuewatch",
        "Technical Skills\nLanguages: Python, Go, SQL\nTools: Docker, Git, Linux",
        "Professional Skills\nTechnical writing, Collaboration",
        "Education\nB.Tech in Information Technology | 2019 - 2023\nFictional Riverdale University",
        "Certifications\nExample Cloud Fundamentals, Fictional Learning Academy | 2024",
    ],
}


def build():
    for filename, blocks in SAMPLES.items():
        with pymupdf.open() as document:
            page = document.new_page()
            y = 45
            for index, text in enumerate(blocks):
                size = 17 if index == 0 else 11
                height = 20 + len(text.splitlines()) * size * 1.5
                if y + height > 790:
                    page = document.new_page()
                    y = 45
                page.insert_textbox(pymupdf.Rect(45, y, 550, y + height), text, fontsize=size, fontname="helv")
                y += height + 8
            document.save(HERE / filename)


if __name__ == "__main__":
    build()
