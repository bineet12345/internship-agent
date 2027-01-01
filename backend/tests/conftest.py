import io
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ.update(DATA_DIR=tempfile.mkdtemp(), ALLOW_PRIVATE_URLS="true", ENABLE_SCHEDULER="false", ALLOWED_HOSTS="testserver", DATABASE_URL="", ENCRYPTION_KEY="",
                  ANTHROPIC_API_KEY="", OPENAI_COMPAT_API_KEY="", ADZUNA_APP_ID="", ADZUNA_APP_KEY="", SMTP_HOST="", BROWSER_CHANNEL=os.environ.get("TEST_BROWSER_CHANNEL", ""))

import docx
import pytest
from fastapi.testclient import TestClient

from app.main import app

RESUME = """Asha Rao
+91 9876543210 | asha.rao@example.com | github.com/asharao-demo | linkedin.com/in/asha-rao-demo | Pune, India
SUMMARY
Third-year student building LLM applications.
EDUCATION
Example Institute of Technology | Pune | B.Tech, Information Technology | CGPA: 8.4 / 10 Aug 2024 – Jun 2028
City School | Class XII | Score: 92% 2022 – 2024
City School | Class X | Score: 95% 2020 – 2022
EXPERIENCE
Research Intern | Demo Labs Sep 2026 – Present
• Evaluating hallucination in voice agents.
PROJECTS
DocChat – Question answering over PDFs | github.com/asharao-demo/docchat 2026 – Present
• Built a RAG pipeline that answers questions over 200 PDFs.
Technologies: Python, LangChain, FastAPI, PostgreSQL
SKILLS
Programming Languages: Python, SQL, JavaScript
AI, ML & LLMs: RAG, Prompt Engineering, PyTorch, LangChain
Software Engineering: Data Structures & Algorithms, Git
CERTIFICATIONS
• Agents Course certificate, Oct 2026"""


def make_docx(text=RESUME) -> bytes:
    d = docx.Document()
    for line in text.split("\n"):
        d.add_paragraph(line)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


class Site(BaseHTTPRequestHandler):
    received: list = []
    changed = False

    def _send(self, body: str, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        name = self.path.split("?")[0].strip("/") or "index"
        f = Path(__file__).parent / "site" / f"{name}.html"
        if "recaptcha" in name:
            return self._send("<p>I'm not a robot</p>")
        if not f.exists():
            return self._send("missing", 404)
        body = f.read_text(encoding="utf-8")
        if Site.changed:
            body = body.replace("<!--extra-->", '<label for="x9">Notice period *</label><input id="x9" name="x9" required>')
        self._send(body)

    def do_POST(self):
        Site.received.append((self.path, self.rfile.read(int(self.headers.get("Content-Length", 0)))))
        self._send("<h1>Thank you for applying</h1><p>Your application has been received.</p>" if "silent" not in self.path else "<h1>Home</h1>")

    def log_message(self, *a):
        pass


@pytest.fixture(scope="session")
def site():
    s = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.fixture(scope="session")
def api():
    with TestClient(app, headers={"X-Requested-With": "internship-agent"}) as c:
        assert c.get("/api/profile").status_code == 401
        assert c.post("/api/auth/setup", json={"password": "correct horse"}).status_code == 200
        r = c.post("/api/resumes", files={"file": ("asha.docx", make_docx())}).json()
        assert r["filled_profile"]
        c.put("/api/settings", json={"automation": {"show_browser": False}})
        yield c


@pytest.fixture
def confirmed(api):
    p = api.get("/api/profile").json()
    api.post("/api/profile/confirm", json={"keys": list(p["data"])})
    return api


def wait(api, aid, seconds=90):
    end = time.time() + seconds
    while time.time() < end:
        a = api.get(f"/api/applications/{aid}").json()
        if a["agent_state"] not in ("queued", "working", "submitting"):
            return a
        time.sleep(.25)
    raise AssertionError("agent did not finish")


def new_app(api, url, title, company, description="Requirements\nPython, RAG, LangChain, FastAPI"):
    j = api.post("/api/jobs", json={"title": title, "company": company, "description": description, "location": "Pune, India", "apply_url": url}).json()
    return api.post(f"/api/jobs/{j['job']['id']}/start").json()["application_id"], j["job"]["id"]


def answers_of(a):
    return {f["label"]: f for s in a["plan"]["steps"] for f in s["fields"]}
