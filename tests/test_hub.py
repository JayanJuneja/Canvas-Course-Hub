"""Runs the real sync against a small pretend Canvas on this computer."""
import json
import os
import re
import stat
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "skills" / "course-hub"
os.environ["COURSE_HUB_HOME"] = tempfile.mkdtemp()
os.environ.pop("CANVAS_TOKEN", None)
sys.path.insert(0, str(ROOT / "scripts"))
import canvas  # noqa: E402
import hub  # noqa: E402

TOKEN = "test-token"


class FakeCanvas(BaseHTTPRequestHandler):
    score, due, busy, seen, elsewhere = 41, "2026-10-20T05:59:00Z", 0, [], ""

    def log_message(self, *a):
        pass

    def do_GET(self):
        F = FakeCanvas
        path, _, query = self.path.partition("?")
        F.seen.append((path, self.headers.get("Authorization"), self.headers.get("User-Agent")))
        here = f"http://127.0.0.1:{self.server.server_address[1]}"
        link = None
        if self.headers.get("Authorization") != f"Bearer {TOKEN}":
            return self.send(401, {"errors": []})
        if F.busy:
            F.busy -= 1
            return self.send(429, {})
        if path == "/api/v1/users/self":
            return self.send(200, {"name": "Sam Student"})
        if path == "/api/v1/leave":
            self.send_response(302)
            self.send_header("Location", F.elsewhere)
            self.end_headers()
            return
        if path == "/api/v1/courses":
            if "page=2" in query:
                body = [{"id": 2, "name": "Logic", "course_code": "PHIL 110", "enrollments": [{"type": "student"}], "hide_final_grades": True},
                        {"id": 3, "access_restricted_by_date": True}]
            else:
                link = f'<{here}/api/v1/courses?page=2>; rel="next"'
                body = [{"id": 1, "name": "Data Structures", "course_code": "CS 210", "apply_assignment_group_weights": True,
                         "syllabus_body": "<h2>Outline</h2><script>bad()</script><table><tr><td>Final</td><td>30%</td></tr></table>",
                         "teachers": [{"display_name": "A. Teacher"}], "term": {"name": "Fall"},
                         "enrollments": [{"type": "student", "computed_current_score": 82.0}]}]
            return self.send(200, body, link)
        if path == "/api/v1/courses/1/assignment_groups":
            return self.send(200, [{"id": 10, "name": "Assignments", "group_weight": 40, "rules": {"drop_lowest": 1, "never_drop": [100]},
                "assignments": [
                    {"id": 100, "name": "A1 </script><b>", "points_possible": 50, "due_at": F.due, "html_url": "https://x.test/1",
                     "submission": {"score": F.score, "submitted_at": "x"}},
                    {"id": 101, "name": "A2", "points_possible": 50, "submission": {"missing": True}},
                    {"id": 102, "name": "Survey", "grading_type": "not_graded", "submission": {}}]}])
        if path == "/api/v1/courses/2/modules":
            return self.send(403, {})
        self.send(200, [])

    def send(self, code, body, link=None):
        data = json.dumps(body).encode()
        self.send_response(code)
        if link:
            self.send_header("Link", link)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def start(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_address[1]}"


class HubTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeCanvas)
        cls.url = start(cls.server)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        FakeCanvas.score, FakeCanvas.due, FakeCanvas.busy = 41, "2026-10-20T05:59:00Z", 0
        for f in hub.HOME.glob("*"):
            f.unlink()
        hub.save("config.json", {"url": self.url, "token": TOKEN})

    def test_sync_reads_everything(self):
        FakeCanvas.seen.clear()
        data, fresh, warnings = hub.sync()
        self.assertEqual([c["code"] for c in data["courses"]], ["CS 210", "PHIL 110"])  # both pages, minus the restricted one
        cs, phil = data["courses"]
        self.assertEqual((cs["score"], cs["weighted"], phil["hidden"]), (82.0, True, True))
        self.assertEqual([(i["status"], i["score"], i["counts"]) for i in cs["groups"][0]["items"]],
                         [("graded", 41, True), ("missing", None, True), ("open", None, False)])
        self.assertEqual(cs["groups"][0]["never_drop"], ["100"])
        self.assertIn("Final | 30%", cs["syllabus"])
        self.assertNotIn("bad()", cs["syllabus"])
        self.assertEqual((fresh, warnings), ([], ["PHIL 110: modules not available"]))
        self.assertTrue(all(ua for _, _, ua in FakeCanvas.seen))

    def test_second_sync_reports_changes(self):
        hub.sync()
        FakeCanvas.score, FakeCanvas.due = 45, "2026-10-22T05:59:00Z"
        data, fresh, _ = hub.sync()
        self.assertEqual([c["kind"] for c in fresh], ["mark", "date"])
        self.assertIn("45/50", fresh[0]["text"])
        self.assertEqual(len(hub.sync()[0]["changes"]), 2)  # kept, not repeated

    def test_failed_sync_keeps_the_old_copy(self):
        hub.sync()
        before = (hub.HOME / "data.json").read_text()
        hub.save("config.json", {"url": self.url, "token": "expired"})
        with self.assertRaisesRegex(canvas.CanvasError, "expire"):
            hub.sync()
        self.assertEqual((hub.HOME / "data.json").read_text(), before)

    def test_waits_when_canvas_is_busy(self):
        FakeCanvas.busy, naps = 2, []
        canvas.Canvas(self.url, TOKEN, sleep=naps.append).get("users/self")
        self.assertEqual(naps, [1, 2])

    def test_token_never_leaves_canvas(self):
        other = ThreadingHTTPServer(("127.0.0.1", 0), FakeCanvas)
        FakeCanvas.elsewhere = start(other) + "/steal"
        FakeCanvas.seen.clear()
        with self.assertRaisesRegex(canvas.CanvasError, "another site"):
            canvas.Canvas(self.url, TOKEN).get("leave")
        self.assertNotIn("/steal", [p for p, _, _ in FakeCanvas.seen])
        other.shutdown()
        other.server_close()
        with self.assertRaises(canvas.CanvasError):
            canvas.clean_base("http://canvas.school.edu")

    @unittest.skipIf(os.name == "nt", "Windows has no owner-only file mode")
    def test_files_are_private(self):
        self.assertEqual(stat.S_IMODE((hub.HOME / "config.json").stat().st_mode), 0o600)

    def test_page_holds_no_token_and_no_loose_markup(self):
        hub.sync()
        page = hub.build()
        self.assertNotIn(TOKEN, page)
        self.assertNotIn("A1 </script>", page)
        self.assertNotRegex(page, r"/\*\{\w+\}\*/")
        self.assertFalse(re.findall(r'(?:src|href)="https?://', page))  # nothing is loaded from the web

    def test_server_answers_only_its_own_page(self):
        calls = []
        s = hub.make_server(0, page=lambda live: "hello", resync=lambda: calls.append(1))
        url = start(s)

        def ask(path, method="GET", **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(url + path, method=method, headers=headers)) as r:
                    return r.status
            except urllib.error.HTTPError as e:
                e.close()
                return e.code
        self.assertEqual(ask("/"), 200)
        self.assertEqual(ask("/", Host="evil.test"), 403)
        self.assertEqual(ask("/config.json"), 404)
        self.assertEqual(ask("/sync", "POST"), 403)
        self.assertEqual(calls, [])
        self.assertEqual(ask("/sync", "POST", **{"X-Course-Hub": "1"}), 200)
        self.assertEqual(calls, [1])
        s.shutdown()
        s.server_close()

    def test_calendar_feed(self):
        ics = ("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261020T055900Z\r\nUID:event-assignment-77\r\n"
               "SUMMARY:Essay\\, part\r\n  1 [PHIL 110]\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261101\r\n"
               "UID:event-assignment-78\r\nSUMMARY:Essay 2 [PHIL 110]\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\nUID:event-calendar-event-5\r\n"
               "DTSTART:20261020T055900Z\r\nSUMMARY:Lecture [PHIL 110]\r\nEND:VEVENT\r\nEND:VCALENDAR")
        items = canvas.parse_feed(ics)["courses"][0]["groups"][0]["items"]
        self.assertEqual([(i["name"], i["due"]) for i in items],
                         [("Essay, part 1", "2026-10-20T05:59:00Z"), ("Essay 2", "2026-11-01T23:59:00")])

    def test_study_file_is_checked(self):
        load = lambda n: json.loads((ROOT / "assets" / n).read_text("utf-8"))
        self.assertEqual(hub.study_problems(load("sample-study.json"), load("sample-data.json")), [])
        bad = {"courses": {"CS 210": {"meets": [{"day": 0, "from": "9", "to": "10:00"}], "topics": [
            {"id": "a", "name": "A", "diagram": {"nodes": [{"id": "x"}], "edges": [{"from": "x", "to": "gone"}]}},
            {"id": "a", "name": "B"}]}, "NOPE 1": {}}}
        self.assertEqual(len(hub.study_problems(bad, load("sample-data.json"))), 4)

    def test_works_before_the_course_is_on_canvas(self):
        (hub.HOME / "config.json").unlink()
        with self.assertRaisesRegex(canvas.CanvasError, "Nothing synced"):
            hub.build()
        hub.save("study.json", {"courses": {"CS 210": {"planned": True, "expected": [{"name": "Quiz 1", "date": "2027-01-15"}]}}})
        self.assertIn("Quiz 1", hub.build())
        fits = lambda key, code: not hub.study_problems({"courses": {key: {}}}, {"courses": [{"id": "9", "code": code}]})
        self.assertTrue(fits("CS 210", "CS 210 (LEC A1 Wi27)"))
        self.assertFalse(fits("CS 21", "CS 210"))


if __name__ == "__main__":
    unittest.main()
