#!/usr/bin/env python3
"""course-hub: sync your Canvas courses and build one web app for all of them."""
import argparse
import base64
import getpass
import json
import os
import re
import sys
import tempfile
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from canvas import Canvas, CanvasError, clean_base, diff, fetch, parse_feed, read_feed  # noqa: E402

ASSETS = Path(__file__).resolve().parent.parent / "assets"
HOME = Path(os.environ.get("COURSE_HUB_HOME") or Path.home() / ".course-hub")
LOCK = threading.Lock()


def load(name, default=None):
    try:
        return json.loads((HOME / name).read_text("utf-8"))
    except FileNotFoundError:
        return default
    except ValueError:
        raise SystemExit(f"{HOME / name} is not valid JSON. Fix it or delete it, then try again.")


def save(name, content):
    """Write privately and in one step, so a failed sync never leaves half a file."""
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not isinstance(content, str):
        content = json.dumps(content, indent=1, ensure_ascii=False)
    fd, tmp = tempfile.mkstemp(dir=HOME)  # mkstemp files are readable by the owner only
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp, HOME / name)
    return HOME / name


def client():
    cfg = load("config.json") or {}
    token = os.environ.get("CANVAS_TOKEN") or cfg.get("token")
    url = os.environ.get("CANVAS_URL") or cfg.get("url")
    if not url or not token:
        raise CanvasError("Not set up yet. Run: hub.py setup")
    return Canvas(url, token), cfg


def sync():
    with LOCK:
        cfg, old = load("config.json") or {}, load("data.json")
        if cfg.get("feed"):
            data, warnings = parse_feed(read_feed(cfg["feed"])), []
        else:
            data, warnings = fetch(*(lambda c, k: (c, k.get("include")))(*client()))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        same = old if old and old.get("source") == data["source"] else None
        fresh = [{**c, "at": now} for c in diff(same, data)]
        data.update(synced=now, changes=(fresh + (same or {}).get("changes", []))[:40], warnings=warnings)
        save("data.json", data)
        return data, fresh, warnings


# ---------- study.json: the part Claude writes ----------

def study_problems(study, data):
    """Plain-language problems in study.json, so a typo shows up here and not as a blank page."""
    bad = []
    flat = lambda t: re.sub(r"[^a-z0-9]", "", str(t).lower())

    def known(key):  # the same rule the app uses: "CS 210" also fits a Canvas code like "CS 210 (LEC A1)"
        return any(key in (c["id"], c["code"]) or re.search(flat(key) + r"(?!\d)", flat(c["code"])) for c in data["courses"])

    if not isinstance(study, dict) or not isinstance(study.get("courses", {}), dict):
        return ["study.json must be an object with a 'courses' object in it"]
    term = study.get("term") or {}
    for d in [term.get("first"), term.get("last"), *(term.get("off") or {})]:
        if d and not re.fullmatch(r"\d{4}-\d\d-\d\d", d):
            bad.append(f"term: '{d}' should look like 2027-01-31")
    for key, c in study.get("courses", {}).items():
        if not c.get("planned") and not known(key):
            bad.append(f"{key}: no Canvas course has this id or code (add \"planned\": true if it is not on Canvas yet)")
        for e in c.get("expected", []):
            if not e.get("name") or not re.fullmatch(r"\d{4}-\d\d-\d\d", str(e.get("date"))):
                bad.append(f"{key}: every expected item needs a name and a date like 2027-01-31")
        for m in c.get("meets", []):
            if m.get("day") not in range(1, 8) or not all(re.fullmatch(r"\d\d:\d\d", str(m.get(k))) for k in ("from", "to")):
                bad.append(f"{key}: a class time needs day 1-7 (1 = Monday) and from/to like 09:00")
        seen = set()
        for t in c.get("topics", []):
            tid = t.get("id")
            if not tid or not t.get("name"):
                bad.append(f"{key}: every topic needs an id and a name")
                continue
            if tid in seen:
                bad.append(f"{key}: topic id '{tid}' is used twice, so ticks would be shared")
            seen.add(tid)
            for s in t.get("can", []):
                if not s.get("id") or not s.get("text"):
                    bad.append(f"{key}/{tid}: every 'can' entry needs an id and text")
            dg = t.get("diagram")
            if dg:
                names = {n.get("id") for n in dg.get("nodes", [])}
                used = {x for e in dg.get("edges", []) for x in (e.get("from"), e.get("to"))}
                used |= {x for s in dg.get("steps", []) for x in s.get("on", [])}
                for x in sorted(map(str, used - names)):
                    bad.append(f"{key}/{tid}: the diagram uses '{x}', which is not one of its nodes")
    return bad


def render(data, study, live=False):
    """One self-contained page: no network requests, so it opens from disk and works offline."""
    js = lambda v: json.dumps(v, ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    font = base64.b64encode((ASSETS / "space-grotesk.woff2").read_bytes()).decode()
    parts = {"FONT": font, "GRADES": (ASSETS / "grades.js").read_text("utf-8"),
             "DATA": js(data), "STUDY": js(study or {"courses": {}}), "LIVE": js(live)}
    page = (ASSETS / "app.html").read_text("utf-8")
    return re.sub(r"/\*\{(\w+)\}\*/", lambda m: parts[m.group(1)], page)


def build(live=False):
    data, study = load("data.json"), load("study.json") or {"courses": {}}
    if not data:
        if not any(c.get("planned") for c in study.get("courses", {}).values()):
            raise CanvasError("Nothing synced yet. Run: hub.py sync")
        data = {"base": "", "source": "api", "synced": None, "courses": [], "changes": [], "warnings": []}
    problems = study_problems(study, data)
    if problems:
        raise CanvasError("study.json needs fixing:\n  " + "\n  ".join(problems))
    return render(data, study, live)


# ---------- local server: keeps syncing while it runs ----------

def make_server(port, page=build, resync=sync):
    state = {"error": ""}

    def run():
        try:
            resync()
            state["error"] = ""
        except CanvasError as e:
            state["error"] = str(e)
        except Exception as e:  # keep serving the last good copy
            state["error"] = f"Sync failed: {type(e).__name__}"
        return state["error"]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, code, body, kind="application/json"):
            body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def ours(self):
            # Another website can point its own name at this computer. Answering only to our own name stops it reading marks.
            port = self.server.server_address[1]
            ok = self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
            if not ok:
                self.reply(403, '{"error":"forbidden"}')
            return ok

        def do_GET(self):
            if not self.ours():
                return
            try:
                if self.path == "/":
                    return self.reply(200, page(True), "text/html")
                if self.path == "/status":
                    return self.reply(200, json.dumps({"synced": (load("data.json") or {}).get("synced"), "error": state["error"]}))
            except (CanvasError, SystemExit) as e:
                return self.reply(500, str(e), "text/plain")
            self.reply(404, "{}")

        def do_POST(self):
            # Browsers will not let another site add this header without permission, which is never given.
            if not self.ours():
                return
            if self.path != "/sync" or self.headers.get("X-Course-Hub") != "1":
                return self.reply(403, '{"error":"forbidden"}')
            err = run()
            self.reply(502 if err else 200, json.dumps({"error": err}))

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.run_sync = run
    return server


def serve(port, minutes, open_page):
    server = make_server(port)
    stop = threading.Event()

    def loop():
        while True:
            err = server.run_sync()
            print(f"{datetime.now():%H:%M} {err or 'synced'}", flush=True)
            if stop.wait(minutes * 60):
                return

    threading.Thread(target=loop, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Your courses are at {url}\nSyncing every {minutes} minutes. Press Ctrl+C to stop.", flush=True)
    if open_page:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        stop.set()


# ---------- commands ----------

def cmd_setup(a):
    if not sys.stdin.isatty():
        raise CanvasError("Setup asks for a secret, so run it yourself in a terminal. Do not paste the token into a chat.")
    if a.feed:
        link = getpass.getpass("Paste your Canvas calendar feed link (it stays hidden): ").strip()
        n = len(parse_feed(read_feed(link))["courses"])
        save("config.json", {"feed": link})
        print(f"Linked. The feed has due dates for {n} course(s). It never includes marks.")
        return
    url = clean_base(a.url or input("Canvas address, for example canvas.school.edu: "))
    print(f"Create a token at {url}/profile/settings under Approved Integrations, then New Access Token.")
    token = getpass.getpass("Paste the token (it stays hidden): ").strip()
    me = Canvas(url, token).get("users/self")
    save("config.json", {"url": url, "token": token})
    print(f"Linked to Canvas as {me.get('name')}. Saved in {HOME / 'config.json'}, which only you can read.")


def cmd_courses(a):
    c, cfg = client()
    listed = c.get("courses", **{"enrollment_state": "active", "enrollment_type": "student", "include[]": ["term"]})
    if a.only is not None:
        ids = {str(x["id"]) for x in listed}
        want = [x for x in a.only.split(",") if x]
        if set(want) - ids:
            raise CanvasError("Not in your active courses: " + ", ".join(sorted(set(want) - ids)))
        cfg["include"] = want
        save("config.json", cfg)
    chosen = cfg.get("include") or []
    for x in listed:
        mark = "*" if not chosen or str(x["id"]) in chosen else " "
        print(f"{mark} {x['id']}  {x.get('course_code')}  {(x.get('term') or {}).get('name') or ''}")
    print("* = in the hub")


def cmd_sync(a):
    data, fresh, warnings = sync()
    print(f"Synced {len(data['courses'])} courses.")
    if not data["courses"]:
        print("Canvas has no open courses for you right now. They show up once your teachers open them.")
    code = {c["id"]: c["code"] for c in data["courses"]}
    for c in fresh:
        print(f"  {code[c['course']]}: {c['text']}")
    for w in warnings:
        print(f"  Skipped: {w}")


def cmd_build(a):
    print(save("app.html", build()))


def cmd_demo(a):
    read = lambda n: json.loads((ASSETS / n).read_text("utf-8"))
    out = Path(a.out)
    out.write_text(render(read("sample-data.json"), read("sample-study.json")), "utf-8")
    print(out.resolve())


def main(argv=None):
    p = argparse.ArgumentParser(prog="hub.py", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="link your Canvas account (run this one yourself)")
    s.add_argument("--url")
    s.add_argument("--feed", action="store_true", help="use the calendar feed: due dates only, no token")
    s.set_defaults(fn=cmd_setup)
    s = sub.add_parser("courses", help="list your courses, or choose which ones to include")
    s.add_argument("--only", metavar="ID,ID", help="keep only these; an empty value brings all back")
    s.set_defaults(fn=cmd_courses)
    sub.add_parser("sync", help="fetch marks, assignments, announcements and modules").set_defaults(fn=cmd_sync)
    sub.add_parser("build", help="write the app as one HTML file").set_defaults(fn=cmd_build)
    s = sub.add_parser("serve", help="open the app and keep it in sync")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--every", type=int, default=30, metavar="MINUTES")
    s.add_argument("--no-open", action="store_true")
    s.set_defaults(fn=lambda a: serve(a.port, max(5, a.every), not a.no_open))
    s = sub.add_parser("demo", help="build the app with made-up courses")
    s.add_argument("--out", default="course-hub-demo.html")
    s.set_defaults(fn=cmd_demo)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except (CanvasError, OSError) as e:
        raise SystemExit(f"{e}")


if __name__ == "__main__":
    main()
