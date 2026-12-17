"""Small, deterministic parser. Uncertain entries remain source lines, never guesses."""
import re
from collections import Counter, defaultdict
from urllib.parse import urlsplit

import pymupdf

MAX_PAGES = 10
HEADINGS = {
    "about": ["summary", "professional summary", "profile", "about me", "career objective", "objective"],
    "skills": ["skills", "technical skills", "skills & tools", "skills and tools", "technologies", "technical expertise"],
    "professional_skills": ["professional skills", "soft skills", "interpersonal skills"],
    "experience": ["experience", "work experience", "professional experience", "employment", "internships", "internship", "internship experience"],
    "projects": ["projects", "academic projects", "personal projects", "selected projects"],
    "education": ["education", "academic qualifications", "academic background"],
    "certifications": ["certifications", "certificates", "certifications & courses"],
    "achievements": ["achievements", "awards", "awards and achievements", "honors", "accomplishments"],
    "activities": ["positions of responsibility", "position of responsibility", "leadership",
                   "extracurricular activities", "extra-curricular activities", "activities", "volunteering"],
}
LOOKUP = {title: key for key, titles in HEADINGS.items() for title in titles}
INLINE = {"skills", "technical skills", "skills & tools", "skills and tools",
          "professional skills", "soft skills"}
EMAIL = re.compile(r"(?<![\w.+-])[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"(?:https?://|www\.|(?:github\.com|linkedin\.com)/)[^\s<>]+", re.I)
PHONE = re.compile(r"(?<!\w)(?:\+\d{1,3}[ .-]?)?(?:\(?\d{2,5}\)?[ .-]?){2,5}\d{2,5}(?!\w)")
ROLE = re.compile(r"\b(developer|engineer|designer|analyst|researcher|scientist|architect|student)\b", re.I)
# Contact icons from LaTeX/Word icon fonts extract as junk characters such as "#" or "§".
ICON_FONT = re.compile(r"awesome|fontello|glyphicon|wingding|dingbat|materialicons|icomoon|academicons", re.I)
MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+"
DATE_ONLY = re.compile(rf"^(?:(?:expected|graduating|graduation|class of)\s+)?(?:{MONTH})?(?:19|20)\d{{2}}"
                       rf"(?:\s*(?:-|–|—|to)\s*(?:(?:{MONTH})?(?:19|20)\d{{2}}|present|current|now|ongoing))?$", re.I)
TECH_PREFIX = re.compile(r"^(?:tech(?:nologies|nology| stack| used)?|tools|stack|built with)\s*:\s*", re.I)


def clean(line):
    text = line.replace("\uf0b7", "•")
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\ue000-\uf8ff]", " ", text)
    text = " ".join(text.split()).strip(" |")
    return re.sub(r"^[·▪–*●◦■]\s+", "• ", text)


def safe_url(value):
    value = value.strip().rstrip(".,;)")
    if value.startswith("www.") or re.match(r"^(github\.com|linkedin\.com)/", value, re.I):
        value = "https://" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if (parts.scheme in {"https", "http"} and "." in host
                and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", part, re.I)
                        for part in host.split("."))
                and parts.username is None and parts.port != 0
                and not re.search(r'[\s<>"\\\x00-\x1f]', value)):
            return value
    except ValueError:
        pass
    return None


def heading(line):
    label, colon, rest = line.partition(":")
    key = LOOKUP.get(label.strip().lower())
    return (key, rest.strip() if colon else "") if key else (None, "")


def ordered_rows(page):
    """PDF blocks can contain text from both columns. Order individual lines instead."""
    rows = []
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        group = 0
        was_bold = False
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if not ICON_FONT.search(s.get("font", ""))]
            text = clean("".join(s["text"] for s in spans))
            if text:
                # A new bold line can start the next title inside a dense text block.
                first = next(s for s in spans if s["text"].strip())
                bold = bool(first["flags"] & pymupdf.TEXT_FONT_BOLD)
                if bold and not was_bold:
                    group += 1
                rows.append((pymupdf.Rect(line["bbox"]), text, (block["number"], group)))
                was_bold = bold
    rows.sort(key=lambda row: (round(row[0].y0 / 3), row[0].x0))
    # Require headings on both sides and a real gap, not just right-aligned dates.
    heads = [rect for rect, text, _ in rows if heading(text)[0]]
    if len(heads) < 2:
        return rows
    left = min(heads, key=lambda r: r.x0)
    right = max(heads, key=lambda r: r.x0)
    if right.x0 - left.x0 < page.rect.width * .20 or left.x1 > right.x0 - 12:
        return rows
    cut = right.x0 - 6
    start = min(left.y0, right.y0) - 3
    top = [row for row in rows if row[0].y0 < start]
    body = [row for row in rows if row[0].y0 >= start]
    if any(r.x0 < cut < r.x1 for r, _, _ in body):
        return rows
    return top + sorted(body, key=lambda row: row[0].x0 >= cut)


def page_links(page, rows):
    """Anchor each annotation to a physical line even if several share its caption."""
    links = defaultdict(list)
    for link in page.get_links():
        url = safe_url(link.get("uri", ""))
        if not url:
            continue
        box = link["from"]
        middle = (box.y0 + box.y1) / 2
        matches = [i for i, (rect, _, _) in enumerate(rows)
                   if rect.y0 <= middle <= rect.y1 and rect.intersects(box)]
        # Using the full height can pick up descenders from the preceding line.
        label = clean(page.get_textbox((box.x0, middle - 1, box.x1, middle + 1)))
        links[matches[0] if len(matches) == 1 else None].append((label, url))
    return links


def join_wrapped(rows, links, page_width):
    """Rejoin lines that the PDF wrapped at the right margin into one sentence."""
    if not rows:
        return []
    left = min(rect.x0 for rect, _, _ in rows)
    right = max(rect.x1 for rect, _, _ in rows)
    merged = []  # (paragraph rect, text, block, links, last line rect)
    for i, (rect, text, block) in enumerate(rows):
        if merged:
            box, previous, first_block, row_links, last = merged[-1]
            wrapped = (last.x1 >= left + .85 * (right - left) and last.x1 >= .7 * page_width
                       and abs(rect.height - last.height) <= .25 * last.height  # same font size
                       and -1 <= rect.y0 - last.y1 < .8 * last.height
                       and box.x0 - 2 <= rect.x0 <= box.x0 + .1 * (right - left)
                       and not text.startswith(("•", "- ")) and not heading(text)[0] and not heading(previous)[0]
                       and not (re.search(r"[.!?:;]$", previous) and text[:1].isupper())
                       and not re.match(r"[A-Z][\w &/+.-]{0,40}:\s", text))  # "GenAI: ..." starts a new line
            if wrapped:
                joined = previous + text if previous.endswith("-") and text[:1].isupper() else previous + " " + text
                merged[-1] = (box | rect, joined, first_block, row_links + links.get(i, []), rect)
                continue
        merged.append((pymupdf.Rect(rect), text, block, list(links.get(i, [])), rect))
    return merged


def extract_document(document):
    pages, embedded = [], []
    for page in document:
        rows = ordered_rows(page)
        links = page_links(page, rows)
        embedded.extend(links[None])
        page_rows = []
        for rect, line, block, row_links, _ in join_wrapped(rows, links, page.rect.width):
            edge = "header" if rect.y0 < 65 else "footer" if rect.y1 > page.rect.height - 55 else None
            page_rows.append((line, edge, block, row_links))
        pages.append(page_rows)
    repeated = Counter()
    for rows in pages:
        repeated.update({(text, edge) for text, edge, _, _ in rows if edge})
    lines = []
    for page_index, rows in enumerate(pages):
        previous = None
        for text, edge, block, links in rows:
            if repeated[text, edge] > 1 and (edge == "footer" or page_index > 0):
                continue
            if edge and re.fullmatch(r"(?:Page\s+)?\d+(?:\s*(?:of|/)\s*\d+)?", text, re.I):
                continue
            if lines and previous != block:
                lines.append("")
            embedded.extend((label, url, len(lines)) for label, url in links)
            lines.append(text)
            previous = block
    return lines, embedded


def parse_profile(lines, embedded=()):
    sections = {key: [] for key in HEADINGS}
    top, current = [], None
    for i, line in enumerate(lines):
        key, inline = heading(line)
        if key and inline and line.partition(":")[0].strip().lower() not in INLINE:
            key = None  # A project can contain its own "Technologies: ..." line.
        if key:
            current = key
            if inline:
                sections[key].append((i, inline))
        elif current:
            sections[current].append((i, line))
        else:
            top.append(line)
    top = [x for x in top if x]
    all_text = "\n".join(lines)
    email = EMAIL.search(all_text)
    email = email.group() if email else None
    phone = None
    for line in top:
        # A contact line, not an education date or project metric.
        for match in PHONE.finditer(line):
            digits = re.sub(r"\D", "", match.group())
            if 10 <= len(digits) <= 15:
                phone = match.group().strip()
                break
    name, headline = None, None
    for line in top[:6]:
        if (not name and 2 <= len(line.split()) <= 9 and len(line) <= 100
                and all(re.sub(r"[-.'’]", "", part).isalpha() for part in line.split())
                and not re.search(r"university|institute|college|resume|curriculum|vitae", line, re.I)
                and not ROLE.search(line) and not heading(line)[0]):
            name = line
            continue
        if (not headline and ROLE.search(line) and len(line) < 90
                and not re.search(r"@|https?://|university|college|institute|\d{4}", line, re.I)):
            headline = line
    # Links stay with the entry whose line shows them (projects, awards, certificates).
    entry_rows = {i for key in ENTRY_SECTIONS for i, _ in sections[key]}
    links, row_links = {}, defaultdict(dict)
    for i, line in enumerate(lines):
        for value in URL.findall(line):
            if line.endswith(value) and value[-1] in "-_=&?" and i + 1 < len(lines):
                tail = lines[i + 1]
                if tail and " " not in tail and not heading(tail)[0]:
                    value += tail
            url = safe_url(value)
            if url:
                if i in entry_rows:
                    row_links[i][url] = value
                else:
                    links[url] = urlsplit(url).netloc.removeprefix("www.")
    for label, url, *positions in embedded:
        if not safe_url(url):
            continue
        # A link without coordinates can still have a unique visible label.
        if not positions and label:
            positions = [i for i, line in enumerate(lines) if label in line]
        label = label.strip("[]() ") or urlsplit(url).netloc.removeprefix("www.")
        if len(positions) == 1 and positions[0] in entry_rows:
            row_links[positions[0]][url] = label
        else:
            links.setdefault(url, label)
    extra = [line for line in top if line not in {name, headline} and line not in links.values() and not EMAIL.search(line)
             and not URL.search(line) and not PHONE.search(line)]
    profile = {"name": name, "headline": headline, "about": [s for _, s in sections["about"] if s],
               "intro": extra, "email": email, "phone": phone,
               "phone_href": re.sub(r"[^+\d]", "", phone) if phone else None,
               "links": [{"label": label, "url": url} for url, label in links.items()]}
    for key in ENTRY_SECTIONS:
        profile[key] = make_entries(sections[key], row_links, listing=key in LISTS, tagged=key in TAGGED)
    for key in ("skills", "professional_skills"):
        profile[key] = [x.lstrip("•- ") for _, x in sections[key] if x.strip("•- ")]
    return profile


DATED = re.compile(r"^(.+?)\s*\|\s*((?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+)?(?:19|20)\d{2}.*)$", re.I)
ENTRY_SECTIONS = ("projects", "education", "experience", "certifications", "achievements", "activities")
LISTS = {"certifications", "achievements", "activities"}  # each bullet is one item
TAGGED = {"projects", "experience"}  # a short comma list under the title becomes tags


def strip_captions(line, labels, whole=False):
    """Remove link captions such as "[Certificate]" from text, or test a "Live Demo | GitHub" line."""
    for label in sorted(labels, key=len, reverse=True):
        label = re.escape(label)
        line = re.sub(label if whole else rf"[\[(]{label}[\])]|\s{label}\s*$", " ", line)
    line = " ".join(line.split()).rstrip(" |·,/")
    return line.strip(" |·•,/") if whole else line


def tags_from(line):
    text = TECH_PREFIX.sub("", line)
    if text.startswith(("•", "- ")) or re.search(r"[:|]|\.$", text):
        return None
    items = [x.strip() for x in re.split(r",(?![^()]*\))", text)]
    if len(items) >= 3 and all(0 < len(x) <= 32 and len(x.split()) <= 4 for x in items):
        return items
    return None


def make_entries(rows, row_links=None, listing=False, tagged=False):
    """A block boundary is a hint. Bullets and standalone links continue their entry."""
    entries = []
    boundary = True
    for position, (index, line) in enumerate(rows):
        if not line:
            boundary = True
            continue
        links = row_links.get(index, {}) if row_links else {}
        caption = bool(links) and not strip_captions(line, [*links.values(), *links], whole=True)
        if links and not caption:
            line = strip_captions(line, links.values()) or line
        # A right-aligned date such as "Expected 2027" belongs to the entry it sits beside.
        if entries and not entries[-1]["date"] and len(entries[-1]["lines"]) <= 2 and DATE_ONLY.match(line):
            entries[-1]["date"] = line
            boundary = False
            continue
        # A linked title has content following in its own block. A caption at
        # the end of a project belongs to the preceding description.
        next_line = rows[position + 1][1] if position + 1 < len(rows) else ""
        dated = DATED.match(line)
        linked_title = caption and boundary and next_line and not URL.fullmatch(line)
        bullet = line.startswith(("•", "- "))
        # Short company suffixes such as "Inc." can still begin a new entry.
        sentence = boundary and not dated and re.search(r"(?:[a-z]{4,}|\d|\))\.$", line)
        continuation = (caption and not linked_title) or (bullet and not listing) or bool(sentence and not listing)
        if not entries or ((boundary or dated or (listing and bullet)) and not continuation):
            title, date = dated.groups() if dated else (line.lstrip("•- "), None)
            entries.append({"title": title, "date": date, "lines": [line], "links": [], "title_url": None, "tags": []})
        elif not caption:
            entries[-1]["lines"].append(line)
        for url, label in links.items():
            if label == entries[-1]["title"]:
                entries[-1]["title_url"] = url
            elif not any(link["url"] == url for link in entries[-1]["links"]):
                entries[-1]["links"].append({"label": label, "url": url})
        boundary = False
    for entry in entries if tagged else ():
        for line in entry["lines"][1:3]:
            tags = tags_from(line)
            if tags:
                entry["tags"] = tags
                entry["lines"].remove(line)
                break
    return entries
