"""Run-scoped HTTP cache and conservative Crossref request pacing."""
import copy
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import feedparser
from article_utils import crossref_date

USER_AGENT = "journal-tracker/2.0"
RETRY_STATUS = {408, 429, 500, 502, 503, 504}


class RequestClient:
    def __init__(self, interval=1.2, attempts=4):
        self.interval = interval
        self.attempts = attempts
        self.last_crossref = None
        self.cache = {}
        self.failures = {}

    def _cached(self, key, operation):
        if key in self.failures:
            raise self.failures[key]
        if key not in self.cache:
            try:
                self.cache[key] = operation()
            except Exception as exc:
                self.failures[key] = exc
                raise
        return copy.deepcopy(self.cache[key])

    def _delay(self, exc, attempt):
        default = (5, 15, 30, 60)[min(attempt, 3)]
        value = getattr(exc, "headers", {}).get("Retry-After") if getattr(exc, "headers", None) else None
        if value:
            try:
                wait = float(value)
            except ValueError:
                try:
                    wait = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
                except (ValueError, TypeError, OverflowError):
                    wait = default
            # Long server-requested pauses are not ignored: abandon this run instead.
            if wait > 120:
                raise exc
            return max(default, wait)
        return default

    def _read(self, url, *, crossref=False, accept="*/*", timeout=25):
        headers = {"User-Agent": USER_AGENT, "Accept": accept}
        for attempt in range(self.attempts):
            if crossref:
                if self.last_crossref is not None:
                    time.sleep(max(0, self.interval - (time.monotonic() - self.last_crossref)))
                self.last_crossref = time.monotonic()
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as resp:
                    return resp.read(), dict(resp.headers.items())
            except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as exc:
                retry = not isinstance(exc, urllib.error.HTTPError) or exc.code in RETRY_STATUS
                if not retry or attempt == self.attempts - 1:
                    raise
                wait = self._delay(exc, attempt)
                # Avoid logging URLs because mailto may contain a private contact address.
                print(f"  HTTP retry {attempt + 1}/{self.attempts - 1}: {type(exc).__name__} ({getattr(exc, 'code', 'network error')}); waiting {wait:.1f}s")
                time.sleep(wait)

    def crossref_json(self, url):
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or parts.hostname != "api.crossref.org":
            raise ValueError("Invalid Crossref URL")
        params = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
        email = (os.environ.get("CROSSREF_MAILTO") or os.environ.get("EMAIL_SENDER") or "").strip()
        if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) and not email.endswith("@example.com"):
            params["mailto"] = email
        url = urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(sorted(params.items()))))
        def fetch():
            body, _ = self._read(url, crossref=True, accept="application/json")
            data = json.loads(body)
            if not isinstance(data.get("message"), dict):
                raise ValueError("Invalid Crossref response")
            return data
        return self._cached(("crossref", url), fetch)

    def crossref_items(self, issn, params, rows=100, max_pages=100):
        """Cursor pagination; sort locally (Crossref no longer allows cursor+sort)."""
        params = dict(params)
        sort = params.pop("sort", None)
        order = params.pop("order", "desc")
        if sort not in (None, "published") or order not in ("asc", "desc"):
            raise ValueError("Unsupported local Crossref ordering")

        def finish(items):
            if sort == "published":
                return sorted(items, key=crossref_date, reverse=order == "desc")
            return items

        cursor = "*"
        result = []
        seen_pages = set()
        for _ in range(max_pages):
            query = urllib.parse.urlencode({**params, "rows": rows, "cursor": cursor})
            data = self.crossref_json(f"https://api.crossref.org/journals/{issn}/works?{query}")["message"]
            items = data.get("items")
            if not isinstance(items, list):
                raise ValueError("Crossref response contains no items list")
            if not items:
                return finish(result)
            signature = tuple(str(i.get("DOI", "")) for i in items)
            if signature in seen_pages:
                raise ValueError("Crossref cursor repeated a page")
            seen_pages.add(signature)
            result.extend(items)
            if len(items) < rows:
                return finish(result)
            cursor = data.get("next-cursor")
            if not cursor:
                raise ValueError("Crossref pagination missing next-cursor")
        raise ValueError("Crossref pagination exceeded safety limit")

    def rss(self, url):
        def fetch():
            body, headers = self._read(url, accept="application/rss+xml,application/atom+xml,application/xml,text/xml,*/*")
            feed = feedparser.parse(body, response_headers={k.lower(): v for k,v in headers.items()})
            if not getattr(feed, "version", "") or (getattr(feed, "bozo", False) and not feed.entries):
                raise ValueError(f"Invalid RSS/Atom response: {getattr(feed, 'bozo_exception', 'not a feed')}")
            if getattr(feed, "bozo", False):
                print("  RSS parse warning; usable entries returned")
            return feed
        return self._cached(("rss", url), fetch)

    def text(self, url):
        def fetch():
            raw, headers = self._read(url, accept="text/html,application/xhtml+xml,*/*")
            ct = next((v for k,v in headers.items() if k.lower()=="content-type"), "")
            charset = re.search(r"charset=([^;\s]+)", ct, re.I)
            return raw.decode(charset.group(1).strip('"') if charset else "utf-8", errors="replace")
        return self._cached(("text", url), fetch)


CLIENT = RequestClient()
