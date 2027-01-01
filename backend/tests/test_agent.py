"""The form agent in a real browser, driven through the same API the dashboard uses."""
import json

from conftest import Site, answers_of, new_app, wait


def test_google_form_two_pages(confirmed, site):
    api = confirmed
    aid, _ = new_app(api, f"{site}/google", "Generative AI Intern", "Google Form Co")
    api.post(f"/api/applications/{aid}/prepare")
    a = wait(api, aid)
    f = answers_of(a)
    assert a["agent_state"] == "needs_input", a["agent_message"]
    assert f["Full Name"]["answer"]["value"] == "Asha Rao"
    assert f["WhatsApp number (10 digit)"]["answer"]["value"] == "9876543210"
    assert f["Year of study"]["answer"]["value"] == "Third Year"
    assert f["CGPA"]["answer"]["value"] == "8.1 - 9"
    assert f["Which of these have you used?"]["answer"]["value"].split("\n") == ["Python", "LangChain"]
    assert f["Gender"]["answer"]["state"] == "needs_input" and not f["Gender"]["answer"]["value"]
    assert a["plan"]["more"] and not Site.received
    assert api.post(f"/api/applications/{aid}/approve", json={}).status_code == 409

    bad = api.put(f"/api/applications/{aid}/answers", json={"answers": {f["Gender"]["key"]: "Robot"}})
    assert bad.status_code == 422
    api.put(f"/api/applications/{aid}/answers", json={"answers": {f["Gender"]["key"]: "Prefer not to say"}, "remember": [f["Gender"]["key"]]})
    api.post(f"/api/applications/{aid}/prepare")
    a = wait(api, aid)
    f = answers_of(a)
    assert len(a["plan"]["steps"]) == 2 and f["GitHub link"]["answer"]["value"] == "https://github.com/asharao-demo"
    why = f["Why do you want this internship?"]
    assert why["answer"]["state"] == "needs_input"  # no AI key, so it is never made up
    a = api.put(f"/api/applications/{aid}/answers", json={"answers": {why["key"]: "I build RAG tools and want to work on them with a team."}}).json()
    assert a["agent_state"] == "review" and a["status"] == "Awaiting Approval"
    assert not Site.received
    assert api.post(f"/api/applications/{aid}/approve", json={}).status_code == 200
    a = wait(api, aid)
    assert a["agent_state"] == "submitted" and a["status"] == "Applied", a["agent_message"]
    path, body = Site.received.pop()
    sent = json.loads(body)
    assert path == "/google-submit" and sent["Full Name"] == "Asha Rao" and sent["Gender"] == "Prefer not to say" and sent["CGPA"] == "8.1 - 9"
    assert sent["Which of these have you used?"] == "Python|LangChain"
    assert api.get(f"/api/applications/{aid}/screen/sent").content[:2] == b"\xff\xd8"
    assert api.post(f"/api/applications/{aid}/approve", json={}).status_code == 409  # never twice
    assert api.post(f"/api/applications/{aid}/prepare").status_code == 409


def test_company_form_with_files(confirmed, site):
    api = confirmed
    aid, jid = new_app(api, f"{site}/company", "AI Engineer Intern", "Files Co")
    api.post(f"/api/jobs/{jid}/letter", json={})
    api.post(f"/api/applications/{aid}/prepare")
    a = wait(api, aid)
    f = answers_of(a)
    assert "Leave this empty" not in f
    assert f["Current city"]["answer"]["state"] == "ready", f["Current city"]
    assert f["Degree"]["answer"]["value"] == "B.Tech / B.E."
    assert f["Expected stipend"]["answer"]["state"] == "blank"
    open_ = [x for x in f.values() if x["answer"]["state"] == "needs_input"]
    assert {x["label"] for x in open_} == {"Are you willing to relocate to Bengaluru?", "I agree to the privacy policy"}
    a = api.put(f"/api/applications/{aid}/answers", json={"answers": {open_[0]["key"]: "Yes", open_[1]["key"]: "yes"}}).json()
    assert a["agent_state"] == "review", a["agent_message"]
    api.post(f"/api/applications/{aid}/approve", json={})
    a = wait(api, aid)
    assert a["agent_state"] == "submitted", a["agent_message"]
    body = Site.received.pop()[1]
    for part in (b"Asha", b"asha.docx", b"Asha_Rao_Cover_Letter.pdf", b"%PDF", b"Pune, Maharashtra, India", b'name="grad"\r\n\r\n2028', b'name="relocate"\r\n\r\ny', b'name="website_hp"\r\n\r\n\r\n'):
        assert part in body, part


def test_changed_form_is_not_sent(confirmed, site):
    api = confirmed
    aid, _ = new_app(api, f"{site}/plain", "Backend Intern", "Changing Co")
    api.post(f"/api/applications/{aid}/prepare")
    assert wait(api, aid)["agent_state"] == "review"
    Site.changed = True
    try:
        api.post(f"/api/applications/{aid}/approve", json={})
        a = wait(api, aid)
    finally:
        Site.changed = False
    assert a["agent_state"] == "stale" and not Site.received and not a["applied_at"]


def test_profile_change_requires_new_preparation(confirmed, site):
    api = confirmed
    aid, _ = new_app(api, f"{site}/plain?2", "Python Developer Intern", "Fresh Co")
    api.post(f"/api/applications/{aid}/prepare")
    assert wait(api, aid)["agent_state"] == "review"
    api.put("/api/profile", json={"data": {"activities": ["Coding club lead"]}})
    r = api.post(f"/api/applications/{aid}/approve", json={})
    assert r.status_code == 409 and "profile changed" in r.json()["detail"]


def test_captcha_login_and_missing_confirmation(confirmed, site):
    api = confirmed
    for page, title, state in (("captcha", "ML Intern", "needs_you"), ("login", "Data Science Intern", "needs_you")):
        aid, _ = new_app(api, f"{site}/{page}", title, page.title() + " Co")
        api.post(f"/api/applications/{aid}/prepare")
        assert wait(api, aid)["agent_state"] == state
    aid, _ = new_app(api, f"{site}/silent", "NLP Intern", "Silent Co")
    api.post(f"/api/applications/{aid}/prepare")
    assert wait(api, aid)["agent_state"] == "review"
    api.post(f"/api/applications/{aid}/approve", json={})
    a = wait(api, aid)
    assert a["agent_state"] == "unconfirmed" and not a["applied_at"]
    Site.received.clear()


def test_pause_blocks_the_agent(confirmed, site):
    api = confirmed
    aid, _ = new_app(api, f"{site}/plain?3", "Frontend Intern", "Pause Co")
    api.post("/api/pause", json={"paused": True})
    assert api.post(f"/api/applications/{aid}/prepare").status_code == 409
    api.post("/api/pause", json={"paused": False})


def test_manual_only_site(confirmed):
    aid, _ = new_app(confirmed, "https://www.linkedin.com/jobs/view/1", "LLM Intern", "Link Co")
    confirmed.post(f"/api/applications/{aid}/prepare")
    a = wait(confirmed, aid)
    assert a["agent_state"] == "failed" and "LinkedIn does not allow" in a["agent_message"]


def test_trusted_auto_apply_rules(confirmed, site):
    from app.db import session
    from app.models import Application
    from app.services import automation
    api = confirmed
    aid, _ = new_app(api, f"{site}/plain?4", "AI Research Intern", "Trust Co")
    api.post(f"/api/applications/{aid}/prepare")
    assert wait(api, aid)["agent_state"] == "review"
    reasons = lambda: (lambda db: automation.trusted_reasons(db, db.get(Application, aid)))(s)
    with session() as s:
        assert "Trusted Auto Apply is off" in reasons()
    for bad in ("docs.google.com", "https://www.linkedin.com/jobs", "jobs.lever.co"):
        assert api.put("/api/settings", json={"automation": {"trusted_sites": [bad]}}).status_code == 422
    r = api.put("/api/settings", json={"automation": {"trusted_enabled": True, "trusted_sites": ["http://127.0.0.1"], "trusted_roles": ["ai"], "trusted_min_score": 60}})
    assert r.status_code == 200
    with session() as s:
        assert reasons() == [], reasons()  # earlier tests sent approved applications on this site
    api.put("/api/settings", json={"automation": {"trusted_daily_limit": 1}})
    with session() as s:
        automation.queue(s, s.get(Application, aid), "submit", "auto", by="auto")
    a = wait(api, aid)
    assert a["agent_state"] == "submitted" and a["submitted_by"] == "auto"
    aid2, _ = new_app(api, f"{site}/plain?5", "Agentic AI Intern", "Second Co")
    api.post(f"/api/applications/{aid2}/prepare")
    wait(api, aid2)
    with session() as s:
        assert "The daily limit is reached" in automation.trusted_reasons(s, s.get(Application, aid2))
    api.put("/api/settings", json={"automation": {"trusted_enabled": False}})
    Site.received.clear()
