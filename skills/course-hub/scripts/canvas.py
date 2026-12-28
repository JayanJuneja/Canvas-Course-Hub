"""Read-only Canvas client. Standard library only, so there is nothing to install."""
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

AGENT = "course-hub/1.0 (personal study dashboard)"  # Canvas rejects requests with no User-Agent


class CanvasError(Exception):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def origin(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme, p.hostname, p.port or (443 if p.scheme == "https" else 80)


def clean_base(url):
    """Accept 'canvas.school.edu' or any page on it. Refuse plain http, which would expose the token."""
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    p = urllib.parse.urlsplit(url)
    if not p.hostname:
        raise CanvasError(f"That does not look like a web address: {url}")
    if p.scheme != "https" and p.hostname not in ("127.0.0.1", "localhost"):
        raise CanvasError("The Canvas address must start with https://")
    return f"{p.scheme}://{p.netloc}"


class SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """urllib re-sends the Authorization header on redirects, so never follow one to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if origin(newurl) != origin(req.full_url):
            raise CanvasError("Canvas redirected to another site, so the request was stopped to protect your token. "
                              "Check the Canvas address.", code)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Canvas:
    def __init__(self, base, token, sleep=time.sleep):
        self.base, self.token, self.sleep = clean_base(base), token, sleep
        self.opener = urllib.request.build_opener(SameHostRedirects)

    def _open(self, url):
        for attempt in range(4):
            req = urllib.request.Request(url, headers={
                "Authorization": f"Bearer {self.token}", "Accept": "application/json", "User-Agent": AGENT})
            try:
                with self.opener.open(req, timeout=30) as r:
                    return json.load(r), r.headers.get("Link", "")
            except urllib.error.HTTPError as e:
                body = e.read(2000).decode("utf-8", "replace")
                limited = e.code == 429 or (e.code == 403 and "rate limit" in body.lower())
                if (limited or e.code >= 500) and attempt < 3:
                    self.sleep(2 ** attempt)
                    continue
                if e.code == 401:
                    raise CanvasError("Canvas did not accept the token. Student tokens expire, so it may be time "
                                      "for a new one: run setup again.", 401) from None
                raise CanvasError(f"Canvas answered {e.code} for {urllib.parse.urlsplit(url).path}", e.code) from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt < 3:
                    self.sleep(2 ** attempt)
                    continue
                raise CanvasError(f"Could not reach Canvas: {getattr(e, 'reason', e)}") from None
            except ValueError:
                raise CanvasError("Canvas sent something that is not data. Check the Canvas address.") from None

    def get(self, path, **params):
        """Fetch every page of a list, or one object."""
        params.setdefault("per_page", 100)
        url = f"{self.base}/api/v1/{path}?{urllib.parse.urlencode(params, doseq=True)}"
        out = []
        while url:
            data, link = self._open(url)
            if not isinstance(data, list):
                return data
            out += data
            m = re.search(r'<([^>]+)>;\s*rel="next"', link)
            url = m.group(1) if m else None
            if url and origin(url) != origin(self.base):
                raise CanvasError("Canvas pointed to another site for the next page, so the request was stopped.")
        return out


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol"}

    def __init__(self):
        super().__init__()
        self.out, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")
        if tag in self.BLOCK:
            self.out.append("\n")
        if tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def text(markup):
    p = _Text()
    p.feed(markup or "")
    p.close()
    lines = (re.sub(r"[ \t\xa0]+", " ", s).strip(" |") for s in "".join(p.out).split("\n"))
    return "\n".join(s for s in lines if s)


def _status(a, s):
    if s.get("excused"):
        return "excused"
    if s.get("score") is not None:
        return "graded"
    if s.get("missing"):
        return "missing"
    if s.get("submitted_at"):
        return "submitted"
    return "open"


def _item(a):
    s = a.get("submission") or {}
    if isinstance(s, list):
        s = s[0] if s else {}
    return {"id": str(a["id"]), "name": a.get("name") or "Untitled", "due": a.get("due_at"),
            "points": a.get("points_possible"), "url": a.get("html_url"), "score": s.get("score"),
            "status": _status(a, s), "late": bool(s.get("late")),
            "counts": not a.get("omit_from_final_grade") and a.get("grading_type") != "not_graded"}


def _course(c, groups, modules, news):
    mine = next((e for e in c.get("enrollments") or [] if e.get("type") in ("student", "StudentEnrollment")), {})
    return {
        "id": str(c["id"]), "code": c.get("course_code") or c.get("name") or str(c["id"]), "name": c.get("name") or "",
        "term": (c.get("term") or {}).get("name"), "teachers": [t.get("display_name") for t in c.get("teachers") or []],
        "score": mine.get("computed_current_score"), "grade": mine.get("computed_current_grade"),
        "hidden": bool(c.get("hide_final_grades")), "weighted": bool(c.get("apply_assignment_group_weights")),
        "syllabus": text(c.get("syllabus_body")),
        "groups": [{
            "id": str(g["id"]), "name": g.get("name") or "", "weight": g.get("group_weight") or 0,
            "drop_lowest": (g.get("rules") or {}).get("drop_lowest", 0),
            "drop_highest": (g.get("rules") or {}).get("drop_highest", 0),
            "never_drop": [str(i) for i in (g.get("rules") or {}).get("never_drop") or []],
            "items": [_item(a) for a in g.get("assignments") or []]} for g in groups],
        "modules": [{"name": m.get("name") or "", "items": [
            {"title": i.get("title") or "", "type": i.get("type"), "url": i.get("html_url")} for i in m.get("items") or []]}
            for m in modules],
        "news": [{"id": str(n["id"]), "title": n.get("title") or "", "date": n.get("posted_at"), "url": n.get("html_url"),
                  "text": text(n.get("message"))[:1200]} for n in news]}


def fetch(client, include=None):
    """Everything the hub shows, plus warnings for the parts a course does not let students read."""
    warnings, out = [], []
    listed = client.get("courses", **{"enrollment_state": "active", "enrollment_type": "student",
                                      "include[]": ["total_scores", "term", "teachers", "syllabus_body"]})
    for c in listed:
        if c.get("access_restricted_by_date") or not (c.get("name") or c.get("course_code")):
            continue
        cid = str(c["id"])
        if include and cid not in include:
            continue

        def part(label, path, **params):
            try:
                return client.get(path, **params)
            except CanvasError as e:
                if e.status in (403, 404):  # a teacher can switch a section off; carry on without it
                    warnings.append(f"{c.get('course_code') or cid}: {label} not available")
                    return []
                raise

        groups = part("assignments", f"courses/{cid}/assignment_groups", **{"include[]": ["assignments", "submission"]})
        modules = part("modules", f"courses/{cid}/modules", **{"include[]": ["items"]})
        since = (datetime.now(timezone.utc) - timedelta(days=45)).strftime("%Y-%m-%d")
        until = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")
        news = part("announcements", "announcements",
                    **{"context_codes[]": [f"course_{cid}"], "start_date": since, "end_date": until})
        out.append(_course(c, groups, modules, news))
    return {"base": client.base, "source": "api", "courses": out}, warnings


# ---------- calendar feed: due dates only, for schools that do not let students create tokens ----------

def read_feed(url):
    p = urllib.parse.urlsplit(url.replace("webcal://", "https://", 1))
    if p.scheme != "https":
        raise CanvasError("The calendar feed address must start with https://")
    req = urllib.request.Request(urllib.parse.urlunsplit(p), headers={"User-Agent": AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError):
        raise CanvasError("Could not read the calendar feed. Copy the link again from Canvas.") from None  # never echo the link


def parse_feed(ics):
    ics = re.sub(r"\r?\n[ \t]", "", ics)
    courses = {}
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", ics, re.S):
        f = {}
        for line in block.strip().splitlines():
            k, _, v = line.partition(":")
            f[k.split(";")[0].upper()] = re.sub(r"\\([,;\\])", r"\1", re.sub(r"\\n", " ", v)).strip()
        uid = f.get("UID", "")
        m = re.match(r"(.*)\s\[([^\]]+)\]$", f.get("SUMMARY", ""))
        t = re.match(r"(\d{4})(\d\d)(\d\d)(?:T(\d\d)(\d\d)(\d\d)(Z?))?", f.get("DTSTART", ""))
        if not m or not t or "assignment" not in uid:  # class meetings and other events are not due dates
            continue
        y, mo, d, h, mi, s, z = t.groups()
        due = f"{y}-{mo}-{d}T{h}:{mi}:{s}{z}" if h else f"{y}-{mo}-{d}T23:59:00"
        code = html.unescape(m.group(2))
        c = courses.setdefault(code, {
            "id": re.sub(r"\W+", "-", code).strip("-").lower(), "code": code, "name": "", "term": None, "teachers": [],
            "score": None, "grade": None, "hidden": True, "weighted": False, "syllabus": "", "modules": [], "news": [],
            "groups": [{"id": "feed", "name": "From the calendar feed", "weight": 0, "drop_lowest": 0,
                        "drop_highest": 0, "never_drop": [], "items": []}]})
        c["groups"][0]["items"].append({
            "id": re.sub(r"\D", "", uid) or uid, "name": m.group(1), "due": due, "points": None,
            "url": f.get("URL"), "score": None, "status": "open", "late": False, "counts": False})
    return {"base": "", "source": "feed", "courses": list(courses.values())}


# ---------- what changed since the last sync ----------

def diff(old, new):
    """One line per thing a student would want to know about."""
    before = {c["id"]: c for c in (old or {}).get("courses", [])}
    out = []
    num = lambda n: f"{n:g}" if isinstance(n, (int, float)) else str(n)
    for c in new["courses"]:
        p = before.get(c["id"])
        if not p:
            continue
        add = lambda kind, msg, url=None: out.append({"course": c["id"], "kind": kind, "text": msg, "url": url})
        was = {i["id"]: i for g in p["groups"] for i in g["items"]}
        for i in (i for g in c["groups"] for i in g["items"]):
            w = was.get(i["id"])
            if not w:
                add("new", f"New: {i['name']}", i["url"])
                continue
            if i["score"] != w["score"] and i["score"] is not None:
                of = f"/{num(i['points'])}" if i["points"] else ""
                add("mark", f"{'Mark changed' if w['score'] is not None else 'New mark'}: {i['name']}, {num(i['score'])}{of}", i["url"])
            if i["due"] != w["due"]:
                add("date", f"Due date changed: {i['name']}", i["url"])
        seen = {n["id"] for n in p["news"]}
        for n in c["news"]:
            if n["id"] not in seen:
                add("news", f"Announcement: {n['title']}", n["url"])
    return out
