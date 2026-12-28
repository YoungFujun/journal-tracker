"""Shared Crossref article normalization. Online publication takes precedence."""
import re
from datetime import datetime

def crossref_date(item):
    for field in ("published-online", "published", "published-print"):
        parts = (item.get(field) or {}).get("date-parts") or [[]]
        pd = parts[0]
        if pd:
            return "-".join(str(p).zfill(2) for p in pd)
    return ""

def crossref_article(item):
    doi = item.get("DOI") or ""
    raw = crossref_date(item)
    display = raw
    if len(raw)==7:
        try:
            display = datetime.strptime(raw, "%Y-%m").strftime("%B %Y")
        except ValueError:
            pass
    return {
        "uid": doi, "doi": doi,
        "title": " ".join(item.get("title") or ["(no title)"]),
        "link": item.get("URL") or f"https://doi.org/{doi}",
        "authors": ", ".join(f"{a.get('given','')} {a.get('family','')}".strip() for a in (item.get("author") or [])[:5]),
        "abstract": re.sub(r"<[^>]+>", "", item.get("abstract") or "").strip(),
        "date": raw, "date_display": display, "date_key": raw,
    }

ARTICLE_FIELDS = "DOI,title,author,published,published-online,published-print,abstract,URL"
