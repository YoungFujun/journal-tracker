import json
import html
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

import feedparser
import http_client
import source_health
from article_utils import crossref_article, crossref_date, ARTICLE_FIELDS

TOP5_RSS_JOURNALS = [
    ("Journal of Political Economy", "https://www.journals.uchicago.edu/action/showFeed?type=etoc&feed=rss&jc=jpe"),
    ("Econometrica", "https://onlinelibrary.wiley.com/feed/14680262/most-recent"),
]

TOP5_CROSSREF_JOURNALS = [
    ("American Economic Review", "0002-8282"),
    ("The Quarterly Journal of Economics", "0033-5533"),
    ("The Review of Economic Studies", "0034-6527"),
]

TOP5_ISSUE_JOURNALS = [
    ("American Economic Review", "0002-8282"),
    ("The Quarterly Journal of Economics", "0033-5533"),
    ("Journal of Political Economy", "0022-3808"),
    ("Econometrica", "0012-9682"),
    ("The Review of Economic Studies", "0034-6527"),
]

TOP5_JOURNAL_NAMES = {name for name, _ in TOP5_RSS_JOURNALS + TOP5_CROSSREF_JOURNALS}
USER_AGENT = http_client.USER_AGENT

SKIP_TITLE_PATTERNS = re.compile(
    r"\b(front\s*matter|back\s*matter|backmatter|frontmatter|erratum|corrigendum"
    r"|turnaround\s*time|recent\s*refer|acknowledgment|election\s*of\s*fellow"
    r"|annual\s*report|report\s*of\s*the\s*secretary|report\s*of\s*the\s*treasurer)\b",
    re.IGNORECASE,
)

OUP_OFFICIAL_ISSUE_SOURCES = {
    "The Quarterly Journal of Economics": {
        "journal_name": "The Quarterly Journal of Economics",
        "issue_url": "https://academic.oup.com/qje/issue",
    },
    "The Review of Economic Studies": {
        "journal_name": "The Review of Economic Studies",
        "archive_url": "https://academic.oup.com/restud/issue-archive/{year}",
        "issue_url_template": "https://academic.oup.com/restud/issue/{volume}/{issue}",
    },
}


class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {"script", "style"}:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag in {"br", "p", "div", "li", "ul", "ol", "section", "article", "tr", "td", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in {"script", "style"} and self._skip_depth:
            self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag in {"p", "div", "li", "ul", "ol", "section", "article", "tr", "td", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip_depth and data:
            self.parts.append(data)


def _fetch_text(url: str) -> str:
    return http_client.CLIENT.text(url)


def _html_to_lines(raw_html: str):
    parser = _HTMLTextExtractor()
    parser.feed(raw_html)
    text = html.unescape("".join(parser.parts))
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"\s+", " ", raw).strip()
        if line:
            lines.append(line)
    return lines


def _clean_html_fragment(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_anchors(raw_html: str, href_pattern: str = None):
    anchors = []
    for href, inner in re.findall(r'<a\b[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', raw_html, flags=re.I | re.S):
        if href_pattern and href_pattern not in href:
            continue
        text = _clean_html_fragment(inner)
        if text:
            anchors.append((text, href))
    return anchors


def _safe_issue_sort_key(volume: str, issue: str):
    def _to_int(value: str):
        match = re.search(r"\d+", str(value))
        return int(match.group()) if match else -1

    return (_to_int(volume), _to_int(issue), str(volume), str(issue))


def _find_line_index(lines, target: str, start: int = 0):
    for idx in range(start, len(lines)):
        if lines[idx] == target:
            return idx
    return -1


def _parse_aer_current_issue():
    raw_html = _fetch_text("https://www.aeaweb.org/journals/aer/current-issue")
    lines = _html_to_lines(raw_html)
    joined = "\n".join(lines)
    match = re.search(r"Vol\.\s*(\d+),\s*No\.\s*(\d+)", joined)
    if not match:
        raise ValueError("AER current issue volume/issue not found")
    volume, issue = match.group(1), match.group(2)

    anchors = []
    seen_titles = set()
    for title, href in _extract_anchors(raw_html, "/articles?id="):
        if title in seen_titles or SKIP_TITLE_PATTERNS.search(title):
            continue
        seen_titles.add(title)
        anchors.append((title, urllib.parse.urljoin("https://www.aeaweb.org", href)))

    start_idx = _find_line_index(lines, f"Vol. {volume}, No. {issue}", 0)
    search_start = start_idx if start_idx >= 0 else 0
    articles = []
    for title, link in anchors:
        idx = _find_line_index(lines, title, search_start)
        if idx < 0:
            continue
        authors = ""
        for probe in range(idx + 1, min(idx + 5, len(lines))):
            if lines[probe].startswith("by "):
                authors = lines[probe][3:].strip()
                break
        doi = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("id", [""])[0]
        articles.append({
            "title": title,
            "link": link,
            "authors": authors,
            "abstract": "",
            "date": "",
            "doi": doi,
        })
        search_start = idx + 1

    if not articles:
        raise ValueError("AER current issue articles not found")

    return {
        "volume": volume,
        "issue": issue,
        "articles": articles,
    }


def _parse_oup_issue_page(journal_name: str, issue_url: str):
    raw_html = _fetch_text(issue_url)
    lines = _html_to_lines(raw_html)
    citation_re = re.compile(
        rf"{re.escape(journal_name)}, Volume (?P<volume>\d+), Issue (?P<issue>[^,]+), .*?https://doi\.org/(?P<doi>\S+)",
        re.I,
    )

    articles = []
    volume, issue = None, None
    for idx, line in enumerate(lines):
        match = citation_re.search(line)
        if not match or idx < 2:
            continue
        title = lines[idx - 2]
        authors = lines[idx - 1]
        if SKIP_TITLE_PATTERNS.search(title):
            continue
        doi = match.group("doi").rstrip(".,;)")
        volume = volume or match.group("volume")
        issue = issue or match.group("issue")
        articles.append({
            "title": title,
            "link": f"https://doi.org/{doi}",
            "authors": authors,
            "abstract": "",
            "date": "",
            "doi": doi,
        })

    if not volume or not issue or not articles:
        raise ValueError(f"{journal_name} official issue page parse failed")

    return {
        "volume": volume,
        "issue": issue,
        "articles": articles,
    }


def _resolve_restud_latest_issue_url():
    # At the beginning of a new year the current archive may not yet contain an issue.
    archive = OUP_OFFICIAL_ISSUE_SOURCES["The Review of Economic Studies"]["archive_url"]
    year = datetime.now(timezone.utc).year
    raw_html = _fetch_text(archive.format(year=year))
    if not re.search(r"Volume \d+, Issue [^,]+,", "\n".join(_html_to_lines(raw_html))):
        raw_html = _fetch_text(archive.format(year=year-1))
    lines = _html_to_lines(raw_html)
    best = None
    for line in lines:
        match = re.search(r"Volume (\d+), Issue ([^,]+),", line)
        if not match:
            continue
        candidate = (match.group(1), match.group(2))
        if best is None or _safe_issue_sort_key(*candidate) > _safe_issue_sort_key(*best):
            best = candidate
    if best is None:
        raise ValueError("REStud archive latest issue not found")
    return OUP_OFFICIAL_ISSUE_SOURCES["The Review of Economic Studies"]["issue_url_template"].format(
        volume=best[0],
        issue=best[1],
    )


def _fetch_json(url: str):
    return http_client.CLIENT.crossref_json(url)


def fetch_top5_recent_articles(cutoff_days: int = 21):
    results, errors = {}, {}
    for name, url in TOP5_RSS_JOURNALS:
        try:
            cutoff = datetime.strptime(source_health.cutoff(name), "%Y-%m-%d")
            feed = http_client.CLIENT.rss(url)
            new_items = []
            dates = []
            for entry in feed.entries:
                uid = entry.get("id") or entry.get("link", "")
                if not uid:
                    continue
                published = entry.get("published_parsed") or entry.get("updated_parsed")
                pub_str = datetime(*published[:3]).strftime("%Y-%m-%d") if published else ""
                if pub_str:
                    dates.append(pub_str)
                if published and datetime(*published[:6]) < cutoff:
                    continue
                authors = ""
                if hasattr(entry, "authors"):
                    authors = ", ".join(a.get("name", "") for a in entry.authors)
                elif hasattr(entry, "author"):
                    authors = entry.author
                summary = re.sub(r"<[^>]+>", "", entry.get("summary", "")).strip()
                new_items.append({
                    "title": entry.get("title", "(no title)").strip(),
                    "link": entry.get("link", "").replace("?af=R", ""),
                    "authors": authors, "abstract": summary, "date": pub_str, "uid": uid,
                    "doi": entry.get("prism_doi", ""),
                })
            source_health.record("recent:"+name, "rss", observed_date=max(dates,default=""),count=len(feed.entries))
            if new_items:
                results[name] = new_items
        except Exception as e:
            errors[name] = str(e)
            source_health.record("recent:"+name, "rss", error=str(e))

    for name, issn in TOP5_CROSSREF_JOURNALS:
        try:
            items = http_client.CLIENT.crossref_items(issn, {
                "sort":"published","order":"desc",
                "filter":f"from-pub-date:{source_health.cutoff(name)},type:journal-article",
                "select":ARTICLE_FIELDS,
            })
            new_items = [crossref_article(item) for item in items if item.get("DOI")]
            source_health.record("recent:"+name,"crossref",observed_date=max((crossref_date(i) for i in items),default=""),count=len(items))
            if new_items:
                results[name] = new_items
        except Exception as e:
            errors[name] = str(e)
            source_health.record("recent:"+name,"crossref",error=str(e))
    return results, errors


def _crossref_issue_history(issn):
    # Use print/issue date rather than the potentially much earlier online date.
    today = datetime.now(timezone.utc).date()
    from_date = (today-timedelta(days=365)).isoformat()
    fields = ARTICLE_FIELDS+",volume,issue"

    def collect(items):
        groups = {}
        for item in items:
            volume, issue = str(item.get("volume") or ""), str(item.get("issue") or "")
            if not volume or not issue:
                continue
            info = groups.setdefault((volume,issue),{"volume":volume,"issue":issue,"articles":[]})
            article = crossref_article(item)
            if article["doi"] and not SKIP_TITLE_PATTERNS.search(article["title"]):
                info["articles"].append(article)
        return {key:info for key,info in groups.items() if info["articles"]}

    groups = collect(http_client.CLIENT.crossref_items(issn, {
        "filter":f"type:journal-article,from-print-pub-date:{from_date},until-print-pub-date:{today.isoformat()}",
        "select":fields, "sort":"published", "order":"desc",
    },rows=200))
    if not groups:
        # Some online-only records have no print date. Still require a real volume/issue.
        groups = collect(http_client.CLIENT.crossref_items(issn, {
            "filter":f"type:journal-article,from-pub-date:{from_date},until-pub-date:{today.isoformat()}",
            "select":fields, "sort":"published", "order":"desc",
        },rows=200))
    return groups


def _fetch_top5_latest_issues_crossref(names=None):
    issue_payload, errors = {}, {}
    for name, issn in TOP5_ISSUE_JOURNALS:
        if names is not None and name not in names:
            continue
        try:
            groups = _crossref_issue_history(issn)
            if not groups:
                raise ValueError("No complete volume/issue found in Crossref print-date window")
            issue_payload[name] = groups[max(groups,key=lambda pair:_safe_issue_sort_key(*pair))]
        except Exception as e:
            errors[name] = str(e)
    return issue_payload, errors


def fetch_top5_latest_issues():
    issue_payload, errors = {}, {}
    official_fetchers = {
        "American Economic Review": _parse_aer_current_issue,
        "The Quarterly Journal of Economics": lambda: _parse_oup_issue_page(
            OUP_OFFICIAL_ISSUE_SOURCES["The Quarterly Journal of Economics"]["journal_name"],
            OUP_OFFICIAL_ISSUE_SOURCES["The Quarterly Journal of Economics"]["issue_url"],
        ),
        "The Review of Economic Studies": lambda: _parse_oup_issue_page(
            OUP_OFFICIAL_ISSUE_SOURCES["The Review of Economic Studies"]["journal_name"],
            _resolve_restud_latest_issue_url(),
        ),
    }
    official_errors = {}
    for name, fetcher in official_fetchers.items():
        try:
            issue_payload[name] = fetcher()
            source_health.record("issue:"+name,"publisher",count=len(issue_payload[name]["articles"]))
        except Exception as e:
            official_errors[name] = str(e)
            print(f"  {name} official issue unavailable: {e}")
    fallback_names = {name for name,_ in TOP5_ISSUE_JOURNALS if name not in issue_payload}
    fallback, fallback_errors = _fetch_top5_latest_issues_crossref(fallback_names)
    issue_payload.update(fallback)
    for name in fallback_names:
        if name in fallback:
            source_health.record("issue:"+name,"crossref",count=len(fallback[name]["articles"]))
        else:
            errors[name] = "; ".join(x for x in (official_errors.get(name,""),fallback_errors.get(name,"No issue returned")) if x)
            source_health.record("issue:"+name,"crossref",error=errors[name])
    return issue_payload, errors


def audit_restud_issues():
    """Independent preview of the known missing official issues, never advances issue state."""
    name = "The Review of Economic Studies"
    recovered, errors = {}, {}
    fallback = None
    for issue in ("4","5","6"):
        try:
            recovered[f"93/{issue}"] = _parse_oup_issue_page(name,f"https://academic.oup.com/restud/issue/93/{issue}")
        except Exception as exc:
            try:
                if fallback is None:
                    fallback = _crossref_issue_history("0034-6527")
                item = fallback.get(("93",issue))
                if not item:
                    raise ValueError("Issue unavailable in Crossref print-date records")
                recovered[f"93/{issue}"] = item
            except Exception as second:
                errors[f"93/{issue}"] = f"{exc}; {second}"
    return recovered, errors


def select_new_articles(public_articles: dict, seen: set, allowed_names=None):
    selected = {}
    allowed = set(allowed_names) if allowed_names is not None else None
    for name, items in public_articles.items():
        if allowed is not None and name not in allowed:
            continue
        seen_dois = _extract_seen_dois(seen)
        filtered = [dict(item) for item in items if item.get("uid") and item["uid"] not in seen
                    and not (item.get("doi") and item["doi"].lower() in seen_dois)]
        if filtered:
            selected[name] = filtered
    return selected


_DOI_RE = re.compile(r'10\.\d{4,}/[^\s&?#"<>]+')


def _extract_seen_dois(seen: set) -> set:
    """从 seen 集合中提取所有可识别的 DOI（小写），供 O(1) 查询。"""
    result = set()
    for s in seen:
        m = _DOI_RE.search(s.lower())
        if m:
            result.add(m.group(0).rstrip('.,;)'))
    return result


def select_issue_sections(public_issue_payload: dict, seen: set, state: dict, allowed_names=None):
    selected = {}
    new_issue_seen = set()
    updated_state = dict(state)
    allowed = set(allowed_names) if allowed_names is not None else None

    # 预计算一次，避免对每篇文章做 O(n) 子串扫描
    seen_lower = {s.lower() for s in seen}
    seen_dois = _extract_seen_dois(seen)

    for name, info in public_issue_payload.items():
        if allowed is not None and name not in allowed:
            continue
        issue_key = f"{info['volume']}/{info['issue']}"
        prev_key = state.get(name, "")
        if prev_key and "/" in prev_key and _safe_issue_sort_key(info["volume"],info["issue"]) <= _safe_issue_sort_key(*prev_key.split("/",1)):
            continue

        marked_articles = []
        for article in info["articles"]:
            doi = article.get("doi", "")
            doi_lower = doi.lower()
            previously_sent = bool(doi_lower and (
                doi_lower in seen_lower or doi_lower in seen_dois
            ))
            if not previously_sent and doi:
                new_issue_seen.add(doi)
            marked = dict(article)
            marked["previously_sent"] = previously_sent
            marked_articles.append(marked)

        if marked_articles:
            selected[name] = {
                "volume": info["volume"],
                "issue": info["issue"],
                "articles": marked_articles,
            }
            updated_state[name] = issue_key

    return selected, new_issue_seen, updated_state
