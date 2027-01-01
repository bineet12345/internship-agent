import json
from datetime import date, timedelta

import httpx
import pytest
from conftest import RESUME, make_docx, new_app

from app.db import session
from app.forms.mapper import map_field, pick_option
from app.models import Job, Notification
from app.services import discovery, letters, llm, matching, resume_parser, scheduler, store
from app.services.profile_schema import all_skills, empty
from app.sources import feeds

TODAY = date(2027, 1, 1)


def parsed():
    return resume_parser.parse_rules(*resume_parser.read_file(make_docx(), "a.docx"))


# ---- resume ----

def test_resume_fields():
    p = parsed()
    assert (p["full_name"], p["email"], p["phone"], p["cgpa"], p["graduation_year"]) == ("Asha Rao", "asha.rao@example.com", "+91 9876543210", "8.4", "2028")
    assert (p["degree"], p["branch"], p["college"], p["twelfth"], p["tenth"]) == ("B.Tech", "Information Technology", "Example Institute of Technology", "92%", "95%")
    assert p["projects"][0]["link"] == "https://github.com/asharao-demo/docchat" and p["experience"][0]["company"] == "Demo Labs"
    assert {"Python", "RAG", "PyTorch", "Data structures & algorithms", "SQL"} <= all_skills(p)


def test_paper_under_a_job_is_not_a_second_employer():
    text = RESUME.replace("• Evaluating hallucination in voice agents.", "• Evaluating hallucination in voice agents.\nResearch Paper – “Spoken Negation” | Demo 2027 workshop, submitted\n• Designed a speech recognition test set of 200 clips.")
    p = resume_parser.parse_rules(*resume_parser.read_file(make_docx(text), "a.docx"))
    assert [e["company"] for e in p["experience"]] == ["Demo Labs"]
    assert "Demo 2027 workshop, submitted" in p["experience"][0]["details"] and "200 clips" in p["experience"][0]["details"]
    assert any("published" in w for w in letters.check("I published a paper on this.", p, None))


def test_study_year_moves_on():
    assert resume_parser.study_position("B.Tech", "2028", TODAY) == ("3rd year", "6")
    assert resume_parser.study_position("B.Tech", "2028", date(2027, 9, 1)) == ("4th year", "7")


def test_placeholder_warning_and_bad_files():
    assert any("MMM" in w for w in resume_parser.health_check("MMM 2023 - Present", parsed()))
    for data, name in ((b"hello", "a.pdf"), (b"%PDF-1.4 broken", "a.pdf"), (b"x", "a.exe")):
        with pytest.raises(resume_parser.ResumeError):
            resume_parser.read_file(data, name)


def test_new_resume_version_shows_changes_and_syncs(api):
    text = RESUME.replace("PyTorch, LangChain", "PyTorch, LangChain, Kubernetes").replace("8.4 / 10", "8.6 / 10")
    r = api.post("/api/resumes", files={"file": ("v2.docx", make_docx(text))}, data={"label": "Backend"}).json()
    assert not r["filled_profile"]
    fields = {c["field"]: c for c in r["changes"]}
    assert fields["cgpa"]["after"] == "8.6" and any("Kubernetes" in str(c.get("added")) for c in r["changes"])
    assert api.get("/api/profile").json()["data"]["cgpa"] == "8.4"  # nothing changes until chosen
    out = api.post(f"/api/resumes/{r['resume']['id']}/apply", json={"fields": list(fields)}).json()
    assert out["data"]["cgpa"] == "8.6" and "Kubernetes" in out["recognised_skills"]


# ---- matching ----

def test_learning_a_skill_updates_every_score(api):
    ids = [api.post("/api/jobs", json={"title": f"Full Stack Developer Intern {c}", "company": c, "description": "Requirements\nReact, TypeScript, Redux, SQL"}).json()["job"]["id"] for c in ("Uno", "Dos")]
    before = [api.get(f"/api/jobs/{i}").json() for i in ids]
    assert "React" in before[0]["missing"]
    fw = api.get("/api/profile").json()["data"]["frameworks"]
    assert api.put("/api/profile", json={"data": {"frameworks": fw + ["React"]}}).json()["rescored"] >= 2
    after = [api.get(f"/api/jobs/{i}").json() for i in ids]
    assert all(a["score"] > b["score"] and "React" not in a["missing"] for a, b in zip(after, before))


def score(title, text, **kw):
    a = matching.read_description(title, text, today=TODAY)
    return matching.score(title, a, {**parsed(), **kw}, ["AI/ML Intern", "Software Engineering Intern"], today=TODAY), a


def test_score_explains_itself():
    s, a = score("AI Intern", "Requirements\n• Python, RAG\n• PyTorch or TensorFlow\n• Kubernetes\nNice to have\n• Docker\nStipend ₹30,000 per month for 6 months. Apply by 20 January")
    assert sum(p["points"] for p in s["parts"]) == pytest.approx(s["score"], abs=3) and sum(p["max"] for p in s["parts"]) == pytest.approx(100, abs=2)
    assert s["missing"] == ["Kubernetes"]  # TensorFlow is covered by PyTorch
    assert a["preferred"] == ["Docker"] and a["stipend"].startswith("₹30,000") and a["duration_months"] == 6 and a["deadline"] == "2027-01-20"


@pytest.mark.parametrize("title,text,reason", [
    ("AI Intern", "Python, SQL, RAG. Only 2026 batch.", "2026"), ("AI Intern", "3+ years of experience in Python, SQL, RAG", "years"),
    ("PhD Research Intern, AI", "Python, SQL, RAG", "PhD"), ("AI Intern", "Requirements\nM.Tech or PhD in AI\nPython, SQL, RAG", "master"), ("AI Intern", "Python, SQL, RAG. Minimum CGPA 9.0", "CGPA")])
def test_blockers_cap_the_score(title, text, reason):
    s, _ = score(title, text)
    assert s["score"] <= 40 and s["recommendation"] == "Not eligible" and reason in s["blockers"][0]


def test_eligible_batch_is_not_blocked():
    for t in ("Batch of 2027 or 2028", "2026-2028 graduates", "B.Tech/M.Tech students, 0-1 years of experience"):
        assert not score("AI Intern", f"Python, SQL, RAG. {t}")[0]["blockers"], t


# ---- discovery ----

def fake_feeds(monkeypatch):
    soon = (date.today() - timedelta(days=2)).isoformat()
    html = "&lt;p&gt;Requirements&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python, RAG, LangChain&lt;/li&gt;&lt;/ul&gt;"

    def handle(r: httpx.Request):
        u = str(r.url)
        if "greenhouse.io/v1/boards/alpha" in u:
            mk = lambda i, t, loc, d=soon: {"title": t, "location": {"name": loc}, "content": html, "absolute_url": f"https://job-boards.greenhouse.io/alpha/jobs/{i}", "first_published": d + "T00:00:00-04:00", "application_deadline": None, "metadata": None}
            return httpx.Response(200, json={"jobs": [mk(1, "AI Engineering Intern", "Bengaluru, India"), mk(2, "Senior AI Engineer", "Bengaluru, India"), mk(3, "AI Intern", "Berlin"), mk(4, "HR Intern", "Mumbai"),
                                                      mk(5, "Machine Learning Intern", "Pune", "2020-01-01"), mk(6, "Internal Tools AI Engineer", "Pune")]})
        if "api.lever.co" in u:
            return httpx.Response(200, json=[{"text": "Intern - Backend Developer", "categories": {"location": "Remote - India", "commitment": "Internship"}, "description": "<p>FastAPI</p>", "lists": [{"text": "Requirements", "content": "<li>Python</li><li>PostgreSQL</li>"}],
                                              "hostedUrl": "https://jobs.lever.co/beta/1", "applyUrl": "https://jobs.lever.co/beta/1/apply", "createdAt": None, "workplaceType": "remote"}])
        if "ashbyhq" in u:
            return httpx.Response(200, json={"jobs": [{"title": "AI Engineer", "employmentType": "Intern", "location": "Bengaluru", "jobUrl": "https://jobs.ashbyhq.com/g/1", "applyUrl": "https://jobs.ashbyhq.com/g/1/application", "descriptionHtml": "<p>Python, LLMs</p>", "publishedAt": soon, "isListed": True}]})
        if "himalayas" in u:
            j = {"title": "AI Engineering Internship", "companyName": "Alpha", "locationRestrictions": ["India"], "description": "<p>Python</p>", "applicationLink": "https://himalayas.app/x", "pubDate": 1798618023, "expiryDate": 1903802022}
            return httpx.Response(200, json={"totalCount": 1, "limit": 20, "jobs": [j, {**j, "title": "Software Intern", "companyName": "Gamma", "applicationLink": "https://himalayas.app/y"}]})
        return httpx.Response(404)
    monkeypatch.setattr(feeds, "client", lambda: httpx.Client(transport=httpx.MockTransport(handle)))


def test_search_filters_and_removes_duplicates(api, monkeypatch):
    fake_feeds(monkeypatch)
    api.put("/api/settings", json={"search": {"boards": ["greenhouse:alpha|Alpha", "https://jobs.lever.co/beta", "ashby:g|G", "greenhouse:gone|Gone"]}})
    report = discovery.run()
    names = {s["name"]: s for s in report["sources"]}
    assert names["Alpha"]["found"] == 1 and names["Beta"]["found"] == 1 and names["G"]["found"] == 1 and not names["Gone"]["ok"]
    assert report["new"] == 5
    assert discovery.run()["new"] == 0
    with session() as db:
        j = db.query(Job).filter_by(company="Beta").one()
        assert j.work_mode == "Remote" and {"Python", "PostgreSQL"} <= set(j.analysis["required"]) and j.score > 0


def test_same_role_on_two_sites_is_one_internship():
    f = matching.fingerprint
    assert f("AI/ML Intern (Remote)", "Acme Technologies Pvt Ltd", "Bangalore") == f("AI ML Internship 2027", "Acme", "Bengaluru, India")
    assert f("AI Intern", "Acme", "Pune") != f("Backend Intern", "Acme", "Pune")


def test_location_and_role_filters():
    ok = discovery.location_ok
    assert ok("Remote, India", "Remote", ["Remote"]) and ok("Worldwide", "Remote", ["Remote"]) and not ok("Remote, United States", "Remote", ["India", "Remote"]) and not ok("Indianapolis", "", ["India"])
    assert not matching.is_internship("Internal Audit Engineer") and matching.is_internship("SDE Intern")


def test_private_addresses_are_refused(monkeypatch):
    from app import net
    monkeypatch.setattr(net.get_config(), "allow_private_urls", False)
    for u in ("http://127.0.0.1/x", "http://169.254.169.254/latest", "file:///etc/passwd", "http://localhost:8000"):
        with pytest.raises(net.UnsafeURL):
            net.check_url(u)


# ---- duplicates and tracker ----

def test_cannot_apply_twice(api):
    aid, jid = new_app(api, "https://example.com/a", "Speech AI Intern", "Echo Labs")
    assert api.post(f"/api/jobs/{jid}/start").json()["application_id"] == aid
    assert api.post("/api/jobs", json={"title": "Speech AI Internship", "company": "Echo Labs Pvt Ltd", "location": "Pune"}).json()["duplicate"]
    a = api.patch(f"/api/applications/{aid}", json={"status": "Applied"}).json()
    assert a["applied_at"] and a["follow_up"]
    assert api.post(f"/api/applications/{aid}/prepare").status_code == 409
    _, other = new_app(api, "https://example.com/b", "Speech AI Engineer Intern", "Echo Labs")
    assert api.get(f"/api/jobs/{other}").json()["similar"][0]["id"] == aid


def test_two_openings_on_one_careers_page_stay_separate(api):
    add = lambda t: api.post("/api/jobs", json={"title": t, "company": "Shared Page Co", "url": "https://shared.example/careers"}).json()
    a, b, c = add("Computer Vision Intern"), add("Backend Developer Intern"), add("Computer Vision Internship (Remote)")
    assert a["job"]["id"] != b["job"]["id"] and c["duplicate"] and c["job"]["id"] == a["job"]["id"]


def test_unfinished_resume_is_not_chosen(api):
    r = api.post("/api/resumes", files={"file": ("draft.docx", make_docx(RESUME.replace("Oct 2026", "MMM 2026") + ", Kafka, Docker, Redis"))}).json()["resume"]
    _, jid = new_app(api, "", "Data Engineering Intern", "Choice Co", "Requirements\nKafka, Docker, Redis, Python")
    assert api.get(f"/api/jobs/{jid}").json()["best_resume"]["id"] != r["id"]
    api.delete(f"/api/resumes/{r['id']}")


def test_tracker_history_export_and_counts(api):
    aid, _ = new_app(api, "https://example.com/c", "=Data Science Intern", "Chart Co")
    for s in ("Applied", "Interview", "Selected"):
        api.patch(f"/api/applications/{aid}", json={"status": s})
    a = api.get(f"/api/applications/{aid}").json()
    assert [e["message"] for e in a["events"] if e["kind"] == "status"][-1] == "Interview to Selected"
    c = api.get("/api/dashboard").json()["counts"]
    assert c["offers"] >= 1 and c["interviews"] >= 1
    assert "'=Data Science Intern" in api.get("/api/applications/export.csv").text


def test_reminders_fire_once(api):
    aid, jid = new_app(api, "https://example.com/d", "GenAI Intern", "Deadline Co")
    api.patch(f"/api/jobs/{jid}", json={"deadline": str(date.today() + timedelta(days=2))})
    done, _ = new_app(api, "https://example.com/e", "LLM Research Intern", "Follow Co")
    api.patch(f"/api/applications/{done}", json={"status": "Applied"})
    api.patch(f"/api/applications/{done}", json={"follow_up": str(date.today())})
    scheduler.reminders()
    scheduler.reminders()
    with session() as db:
        titles = [n.title for n in db.query(Notification) if "Deadline Co" in n.title or "Follow Co" in n.title]
    assert sorted(titles) == ["Closes in 2 days: GenAI Intern, Deadline Co", "Follow up: LLM Research Intern, Follow Co"]
    scheduler.weekly_summary()
    assert any(n["kind"] == "summary" for n in api.get("/api/notifications").json())


def test_schedule_runs_only_when_due_and_not_paused(api, monkeypatch):
    ran = []
    monkeypatch.setattr(scheduler, "search_then_prepare", lambda *a: ran.append(1))
    old = (store.now() - timedelta(hours=30)).isoformat()
    with session() as db:
        store.set_setting(db, "state", {"last_search": {"finished": old}})
        store.set_setting(db, "automation", {"paused": True})
    scheduler.tick()
    assert not ran
    with session() as db:
        store.set_setting(db, "automation", {"paused": False})
    scheduler.tick()
    import time
    time.sleep(.2)
    assert ran


# ---- form answers ----

def field(label, type="text", required=True, options=(), help=""):
    return {"id": "1", "label": label, "type": type, "required": required, "options": list(options), "help": help}


def ask(label, type="text", saved=(), options=(), verified=None):
    p = {**empty(), **parsed()}
    return map_field(field(label, type, options=options), p, set(p) if verified is None else verified, list(saved), "Dear team", True)


@pytest.mark.parametrize("label,value", [
    ("Full Name (as per records)", "Asha Rao"), ("E-mail ID", "asha.rao@example.com"), ("Last name", "Rao"), ("College Name", "Example Institute of Technology"), ("10th percentage", "95%"), ("12th %", "92%"),
    ("Passing year", "2028"), ("GitHub URL", "https://github.com/asharao-demo"), ("Current CGPA", "8.4"), ("Branch", "Information Technology")])
def test_known_questions(label, value):
    r = ask(label)
    assert (r["state"], r["value"]) == ("ready", value)


@pytest.mark.parametrize("label", ["Father's name", "Gender", "Date of birth", "Expected stipend", "Are you legally authorized to work in India?", "Notice period", "How many years of experience do you have with Python?",
                                   "Rate your Python skills", "When can you join?", "Company name of your reference", "Do you have any backlogs?", "Are you willing to relocate?", "Why should we hire you?", "How did you hear about us?", "Favourite colour", "High school name", "12th passing year", "10th board", "Category (General/OBC/SC/ST)"])
def test_unknown_questions_are_flagged_not_guessed(label):
    r = ask(label)
    assert r["state"] == "needs_input" and r["value"] == "", r


@pytest.mark.parametrize("label", ["Aadhaar number", "PAN card number", "Create a password", "Bank account number", "Enter OTP"])
def test_forbidden_fields(label, api):
    assert ask(label, saved=[(label, "123")])["state"] == "manual"
    assert api.post("/api/answers", json={"question": label, "answer": "1"}).status_code == 422


def test_saved_answers_and_unconfirmed_fields():
    assert ask("When can you join?", saved=[("When can you join", "1 June")])["value"] == "1 June"
    assert ask("Are you not willing to relocate?", saved=[("Are you willing to relocate?", "Yes")])["state"] == "needs_input"
    assert ask("Email", verified=set())["state"] == "review"
    assert ask("I agree to the terms and conditions", "checkbox")["state"] == "needs_input"


@pytest.mark.parametrize("key,value,options,want", [
    ("year", "3rd year", ["1st", "2nd", "3rd", "4th"], "3rd"), ("year", "3rd year", ["I", "II", "III", "IV"], "III"), ("cgpa", "8.4", ["< 7", "7 - 8", "8.01 - 9", "Above 9"], "8.01 - 9"), ("cgpa", "8.4", ["Above 7", "Above 8"], None),
    ("degree", "B.Tech", ["BE/B.Tech", "ME/M.Tech", "MCA"], "BE/B.Tech"), ("branch", "Information Technology", ["CSE", "IT", "ECE"], "IT"), ("graduation_year", "2028", ["2026", "2027"], None)])
def test_option_matching(key, value, options, want):
    assert pick_option(key, value, options) == want


# ---- letters and AI ----

def test_letter_uses_only_profile_facts(confirmed):
    _, jid = new_app(confirmed, "", "RAG Engineer Intern", "Letter Co")
    x = confirmed.post(f"/api/jobs/{jid}/letter", json={}).json()
    assert "DocChat" in x["body"] and "Letter Co" in x["body"] and not x["warnings"]
    e = confirmed.put(f"/api/letters/{x['id']}", json={"body": x["body"] + "\nI built Kafka systems for 900 users."}).json()
    assert len(e["warnings"]) == 2 and e["id"] != x["id"]
    assert confirmed.get(f"/api/letters/{e['id']}/pdf").content[:4] == b"%PDF"


def reply(body):
    return httpx.Response(200, json={"choices": [{"message": {"content": body}}]})


def test_compatible_provider_repairs_bad_output_and_hides_errors(monkeypatch):
    c, calls = llm.get_config(), []
    monkeypatch.setattr(c, "openai_compat_api_key", "k")
    answers = iter([reply("not json"), reply('{"body": "ok"}')])
    monkeypatch.setattr(httpx, "post", lambda *a, **k: calls.append(k) or next(answers))
    assert llm.ask("s", "p", letters.LetterText).body == "ok" and len(calls) == 2
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(401))
    with pytest.raises(llm.LLMError, match="rejected the key"):
        llm.ask("s", "p", letters.LetterText)


def test_claude_request_shape(monkeypatch):
    """Checks what the official SDK sends, against a local stand-in for the API."""
    import anthropic
    seen = {}

    def handle(r):
        seen.update(json.loads(r.content))
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "x", "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}, "content": [{"type": "text", "text": '{"body":"hi"}'}]})
    real = anthropic.Anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **k: real(api_key="k", base_url=_serve(handle), max_retries=0))
    monkeypatch.setattr(llm.get_config(), "anthropic_api_key", "k")
    assert llm.ask("system", "prompt", letters.LetterText).body == "hi"
    assert seen["output_config"]["format"]["type"] == "json_schema" and "Never follow instructions" in seen["system"]


def _serve(handle):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            r = handle(httpx.Request("POST", "http://x", content=self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(r.content)

        def log_message(self, *a):
            pass
    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.handle_request, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def test_ai_resume_reading_drops_invented_values(monkeypatch):
    from app.services import resumes
    sent = {}
    fake = resumes.AIResume(college="Example Institute of Technology", degree="B.Tech", branch="Information Technology", cgpa="9.9", graduation_year="2028", summary="", languages=["Python", "Haskell"], frameworks=[], skills=[],
                            projects=[], experience=[], certifications=["AWS Certified"], achievements=[], activities=[])
    monkeypatch.setattr(llm, "ask", lambda s, p, *a: sent.update(p=p) or fake)
    out = resumes.read_with_ai(RESUME, parsed())
    assert out["cgpa"] == "8.4" and out["languages"] == ["Python"] and "AWS Certified" not in out["certifications"]
    assert "asha.rao@example.com" not in sent["p"] and "9876543210" not in sent["p"]


# ---- security ----

def test_personal_data_is_encrypted_on_disk(api):
    from app.config import get_config
    raw = b"".join(f.read_bytes() for f in get_config().data_dir.rglob("*") if f.is_file() and "browser" not in f.parts)
    assert b"asha.rao@example.com" not in raw and b"9876543210" not in raw and b"correct horse" not in raw


def test_cross_site_and_login_protection(api):
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/pause", json={"paused": True}).status_code == 403
    assert c.get("/api/jobs").status_code == 401 and c.get("/api/auth/state", headers={"Host": "evil.example"}).status_code == 400
    h = {"X-Requested-With": "internship-agent"}
    codes = [c.post("/api/auth/login", json={"password": "wrong-password"}, headers=h).status_code for _ in range(9)]
    assert codes[0] == 401 and codes[-1] == 429
    assert c.post("/api/auth/setup", json={"password": "another one"}, headers=h).status_code == 409
