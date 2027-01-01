"""The application agent. One browser, one worker thread, one task at a time.

prepare : open the form, fill it, take screenshots, stop. Nothing is sent.
submit  : open it again, check the questions are unchanged, fill the approved answers, read every
          field back, then press the form's submit button once.
handoff : fill what it can in a visible window and leave the rest (login, CAPTCHA, consent) to you.
"""
import logging
import queue
import re
import threading
from datetime import timedelta

from playwright.sync_api import Error as PWError
from playwright.sync_api import sync_playwright
from sqlalchemy import select

from ..config import get_config
from ..crypto import encrypt
from ..db import session
from ..models import Application, SavedAnswer, now
from ..net import UnsafeURL, check_url, manual_only
from ..services import letters, resumes, store
from . import browser as b
from .mapper import draft_open_questions, map_field, norm

log = logging.getLogger(__name__)
MAX_STEPS = 12


class Stop(Exception):
    """Ends the task and leaves the application in `state` with a message for the user."""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state, self.message = state, message


class Agent:
    def __init__(self):
        self.q: queue.Queue = queue.Queue()
        self.cancel = threading.Event()
        self.current: int | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._pw = self._ctx = None
        self._visible = None

    # ---- called from the web server ----
    def enqueue(self, kind: str, app_id: int = 0, **kw):
        with self._lock:
            if not self._thread or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="application-agent", daemon=True)
                self._thread.start()
        self.q.put((kind, app_id, kw))

    def stop_now(self):
        """Stop the running task before its next action and drop everything waiting."""
        dropped = []
        while True:
            try:
                dropped.append(self.q.get_nowait()[1])
            except queue.Empty:
                break
        if self.current is not None:
            self.cancel.set()
        with session() as db:
            for a in db.scalars(select(Application).where(Application.id.in_(dropped), Application.agent_state == "queued")):
                a.agent_state, a.agent_message = "stopped", "Stopped before it started."

    # ---- worker thread ----
    def _loop(self):
        while True:
            kind, app_id, kw = self.q.get()
            self.cancel.clear()
            self.current = app_id
            try:
                if kind == "login":
                    self._login(kw["url"])
                else:
                    self._run(kind, app_id, kw)
            except Exception:
                log.exception("Agent task failed")
            finally:
                self.current = None
                self.q.task_done()

    def _run(self, kind, app_id, kw):
        page = None
        try:
            with session() as db:
                app = db.get(Application, app_id)
                if not app or app.agent_state != "queued":
                    return
                app.agent_state, app.agent_message = "working", "Opening the form"
            page = self._open(app_id, visible=True if kind == "handoff" else None)
            getattr(self, "_" + kind)(app_id, page, **kw)
        except Stop as s:
            self._finish(app_id, s.state, s.message)
        except UnsafeURL as e:
            self._finish(app_id, "failed", str(e))
        except PWError as e:
            log.warning("Browser error: %s", e)
            text = str(e)
            submitting = self._state(app_id) == "submitting"
            self._finish(app_id, "unconfirmed" if submitting else "failed",
                         "The browser stopped while sending, so it is not certain the application went through. Check your email before trying again." if submitting
                         else "No browser is installed for the agent yet. Run setup again." if "Executable doesn't exist" in text
                         else "The browser window could not open on this computer." if "headed browser" in text or "XServer" in text
                         else "The browser window was closed." if "closed" in text else "The page took too long or could not be opened. Check the link and try again.")
        except Exception:
            log.exception("Unexpected agent error")
            self._finish(app_id, "unconfirmed" if self._state(app_id) == "submitting" else "failed", "Something unexpected went wrong. The details are in the log window.")
        finally:
            if page and kind != "handoff":
                try:
                    page.close()
                except PWError:
                    pass
            if not self._visible or kind != "handoff":
                self._close_if_idle()

    def _state(self, app_id):
        with session() as db:
            return db.get(Application, app_id).agent_state

    def _finish(self, app_id, state, message, log_it=True):
        with session() as db:
            app = db.get(Application, app_id)
            app.agent_state, app.agent_message = state, message
            if state == "review":
                app.status = "Awaiting Approval" if app.status in ("Discovered", "Shortlisted", "Ready to Apply") else app.status
            elif state in ("needs_input", "needs_you", "handoff") and app.status in ("Discovered", "Shortlisted", "Awaiting Approval"):
                app.status = "Ready to Apply"
            if log_it:
                store.log_event(db, app, state, message)
            db.commit()
            if state in ("review", "needs_input", "needs_you", "unconfirmed", "failed"):
                title = {"review": "Ready for your approval", "needs_input": "Needs your answer", "needs_you": "Needs you in the browser", "unconfirmed": "Check this application", "failed": "Could not prepare"}[state]
                store.notify(db, f"agent:{app_id}:{now().isoformat()}", state, f"{title}: {app.job.title}, {app.job.company}", message, f"/apply/?id={app_id}")

    def _note(self, app_id, message):
        with session() as db:
            db.get(Application, app_id).agent_message = message

    def _check_cancel(self):
        if self.cancel.is_set():
            raise Stop("stopped", "Stopped by you. Nothing was sent.")

    # ---- browser ----
    def _context(self, visible: bool | None):
        if visible is None:
            with session() as db:
                visible = store.get_setting(db, "automation")["show_browser"]
        if self._ctx:
            try:
                self._ctx.pages  # noqa: B018
                self._ctx.cookies("https://example.com")
                if self._visible == visible or (self._visible and not visible):
                    return self._ctx
            except PWError:
                pass
            self._close()
        cfg = get_config()
        self._pw = self._pw or sync_playwright().start()
        # A separate browser profile: logins you make here stay here. No attempt is made to hide that it is automated.
        self._ctx = self._pw.chromium.launch_persistent_context(str(cfg.data_dir / "browser"), headless=not visible, channel=cfg.browser_channel or None,
                                                                viewport={"width": 1180, "height": 860}, accept_downloads=False)
        self._visible = visible
        return self._ctx

    def _close(self):
        try:
            if self._ctx:
                self._ctx.close()
        except PWError:
            pass
        self._ctx = None

    def _close_if_idle(self):
        """Close the browser after the last task unless a handed-over form is still open in it."""
        if self.q.empty() and self._ctx:
            try:
                if not [p for p in self._ctx.pages if p.url not in ("about:blank", "")]:
                    self._close()
            except PWError:
                self._ctx = None

    def _open(self, app_id, visible=None):
        with session() as db:
            app = db.get(Application, app_id)
            url = app.job.apply_url
        if not url:
            raise Stop("failed", "This internship has no application link. Add one on its page.")
        if name := manual_only(url):
            raise Stop("failed", f"{name} does not allow automated applying. Open the listing yourself. If it leads to a company form, paste that form's link here and the agent can fill it.")
        check_url(url)
        page = self._context(visible).new_page()
        page.set_default_timeout(20000)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        b.settle(page)
        check_url(page.url)
        if name := manual_only(page.url):
            raise Stop("failed", f"The link leads to {name}, which does not allow automated applying. Apply there yourself and mark it as applied.")
        return page

    def _login(self, url):
        check_url(url)
        page = self._context(True).new_page()
        page.goto(url, wait_until="domcontentloaded", timeout=45000)

    # ---- tasks ----
    def _load(self, app_id):
        """Everything needed to answer questions, read fresh so the newest profile is always used."""
        with session() as db:
            app = db.get(Application, app_id)
            p = store.get_profile(db)
            resume = app.resume or resumes.choose(db, app.job)
            if resume and not app.resume_id:
                app.resume_id = resume.id
            letter = app.letter
            saved = [(s.question, s.answer) for s in db.scalars(select(SavedAnswer))]
            return {"job": app.job, "profile": p.data, "verified": set(p.verified), "version": p.version, "saved": saved, "overrides": dict((app.plan or {}).get("overrides", {})),
                    "resume": {"name": resume.filename, "mimeType": resume.mime, "buffer": resumes.file_bytes(resume)} if resume else None, "resume_id": resume.id if resume else None,
                    "letter": letter.body if letter else None, "letter_id": letter.id if letter else None, "letter_ok": bool(letter and not letter.warnings),
                    "letter_file": {"name": re.sub(r"\W+", "_", p.data["full_name"] or "Cover") + "_Cover_Letter.pdf", "mimeType": "application/pdf", "buffer": letters.pdf(letter.body, p.data)} if letter else None}

    def _guard(self, page):
        if b.captcha_visible(page):
            raise Stop("needs_you", "The site shows a CAPTCHA or human check. Choose Finish in browser: the agent fills the form and you complete the check.")
        if b.login_wall(page):
            raise Stop("needs_you", "The form needs you to sign in. Choose Sign in, log in yourself in the agent's browser window, then prepare again.")

    def _fill_all(self, page, frame, kind, fields, ctx, strict) -> None:
        """Files first (some sites read the resume and overwrite fields), then everything else."""
        for f in sorted(fields, key=lambda f: f["type"] != "file"):
            self._check_cancel()
            a = f["answer"]
            if a["state"] not in ("ready", "review") or a["value"] == "":
                continue
            upload = {"resume": ctx["resume"], "letter": ctx["letter_file"]}.get(a["value"]) if f["type"] == "file" else None
            try:
                if f["type"] == "file" and not upload:
                    raise b.FillError("The file is no longer available.")
                b.fill(frame, kind, f, a["value"], upload)
                if f["type"] == "file":
                    page.wait_for_timeout(1200)
            except b.FillError as e:
                if strict:
                    raise Stop("needs_input", f'Could not fill "{f["label"][:80]}". {e} Nothing was sent.') from e
                f["answer"] = {"state": "needs_input" if f["required"] else "blank", "value": "", "source": "", "reason": str(e)}
        for f in fields:  # read everything back
            a = f["answer"]
            if a["state"] in ("ready", "review") and a["value"] and f["type"] not in ("file",):
                seen = b.read_back(frame, kind, f)
                same = seen is not None and (re.sub(r"\s+", "", seen) == re.sub(r"\s+", "", a["value"]) or f["type"] in ("combobox", "checkbox")
                                             or f["type"] == "tel" and re.sub(r"\D", "", seen)[-10:] == re.sub(r"\D", "", a["value"])[-10:])
                if not same:
                    why = "The form changed or cut this answer after it was typed." + (f' It now shows "{seen[:60]}".' if seen else "")
                    if strict:
                        raise Stop("needs_input", f'"{f["label"][:80]}": {why} Nothing was sent.')
                    a["state"], a["reason"] = ("needs_input" if f["required"] else "review"), why

    def _shot(self, app_id, page, n) -> str:
        folder = get_config().data_dir / "screens"
        folder.mkdir(exist_ok=True)
        name = f"{app_id}-{n}.enc"
        try:
            (folder / name).write_bytes(encrypt(page.screenshot(full_page=True, type="jpeg", quality=70, timeout=15000)))
            return name
        except PWError:
            return ""

    def _walk(self, app_id, page, ctx):
        """Fill page after page of the form. Returns (steps, more_pages_left)."""
        steps, used = [], {}
        while len(steps) < MAX_STEPS:
            self._check_cancel()
            self._guard(page)
            frame, form = b.find_form(page) if not steps else b.scan(page)
            self._guard(page)
            if not form["fields"] and not steps:
                raise Stop("failed", "No application form was found at this link. Open it yourself, go to the page with the form, and paste that address here.")
            self._note(app_id, f"Filling page {len(steps) + 1}")
            answers = {f["id"]: map_field(f, ctx["profile"], ctx["verified"], ctx["saved"], ctx["letter"], bool(ctx["resume"]), ctx["letter_ok"]) for f in form["fields"]}
            for f in form["fields"]:
                base = f"{norm(f['label'])[:120]}|{f['type']}"
                used[base] = used.get(base, 0) + 1
                f["key"] = f"{base}|{used[base]}"
            open_fields = [f for f in form["fields"] if f["key"] not in ctx["overrides"]]
            draft_open_questions(open_fields, answers, ctx["profile"], ctx["job"])
            for f in form["fields"]:
                f["answer"] = answers[f["id"]]
                if f["key"] in ctx["overrides"] and f["answer"]["state"] != "manual":
                    v = ctx["overrides"][f["key"]]
                    f["answer"] = {"state": "ready" if v else "needs_input" if f["required"] else "blank", "value": v, "source": "Your answer" if v else "", "reason": ""}
            self._fill_all(page, frame, form["kind"], form["fields"], ctx, strict=False)
            shot = self._shot(app_id, page, len(steps) + 1)
            steps.append({"fields": form["fields"], "signature": b.signature(form["fields"]), "kind": form["kind"], "screen": shot})
            nxt = None if b.button(frame, b.SUBMIT) else b.button(frame, b.NEXT)
            if not nxt:
                return steps, False
            if any(f["answer"]["state"] in ("needs_input", "manual") for f in form["fields"]):
                return steps, True
            nxt.click()
            b.settle(page)
            if b.signature(b.scan(page)[1]["fields"]) == steps[-1]["signature"]:
                steps[-1]["problem"] = "The form would not move to its next page. One of these answers was probably rejected; the screenshot shows which."
                return steps, True
        raise Stop("failed", "This form has more pages than the agent handles.")

    def _prepare(self, app_id, page):
        ctx = self._load(app_id)
        steps, more = self._walk(app_id, page, ctx)
        fields = [f for s in steps for f in s["fields"]]
        open_, manual = [sum(f["answer"]["state"] == s for f in fields) for s in ("needs_input", "manual")]
        problem = next((s["problem"] for s in steps if s.get("problem")), "")
        with session() as db:
            app = db.get(Application, app_id)
            app.plan = {"steps": steps, "more": more, "overrides": ctx["overrides"], "url": page.url, "prepared_at": now().isoformat(), "profile_version": ctx["version"],
                        "resume_id": ctx["resume_id"], "letter_id": ctx["letter_id"]}
        if open_ or problem:
            raise Stop("needs_input", problem or f"{open_} question{'s need' if open_ != 1 else ' needs'} your answer" + (" before the next page can be opened." if more else "."))
        if manual:
            raise Stop("needs_you", f"{manual} item{'s' if manual != 1 else ''} only you can complete. Choose Finish in browser.")
        raise Stop("review", "Filled and checked. Review the answers, then approve to send.")

    def _submit(self, app_id, page, by="agent"):
        ctx = self._load(app_id)
        with session() as db:
            plan = db.get(Application, app_id).plan
        for n, step in enumerate(plan["steps"]):
            self._check_cancel()
            self._guard(page)
            frame, form = b.find_form(page) if n == 0 else b.scan(page)
            if b.signature(form["fields"]) != step["signature"]:
                raise Stop("stale", "The form has changed since you approved it. Nothing was sent. Prepare it again and review the new version.")
            fields = [{**live, "answer": old["answer"]} for live, old in zip(form["fields"], step["fields"])]
            self._note(app_id, f"Filling page {n + 1} with the approved answers")
            self._fill_all(page, frame, form["kind"], fields, ctx, strict=True)
            if n < len(plan["steps"]) - 1:
                nxt = b.button(frame, b.NEXT)
                if not nxt:
                    raise Stop("stale", "The form has changed since you approved it. Nothing was sent. Prepare it again.")
                nxt.click()
                b.settle(page)
        self._guard(page)
        send = b.button(frame, b.SUBMIT)
        if not send:
            raise Stop("needs_you", "The submit button was not found. Choose Finish in browser and press it yourself.")
        with session() as db:  # last look at the pause switch, then record the attempt before pressing anything
            if store.is_paused(db) or self.cancel.is_set():
                raise Stop("stopped", "Automation is paused. Nothing was sent.")
            app = db.get(Application, app_id)
            app.agent_state, app.agent_message = "submitting", "Sending"
            store.log_event(db, app, "submitting", "Pressing the form's submit button")
        before = signature_now = b.signature(form["fields"])
        send.click()
        confirmed = False
        for _ in range(24):
            page.wait_for_timeout(500)
            text = " ".join(self._body(f) for f in page.frames)
            if b.DONE.search(text) or re.search(r"/formResponse|/thanks|/thank-you|/confirmation|/success", page.url):
                signature_now = b.signature(b.scan(page)[1]["fields"])
                if signature_now != before:
                    confirmed = True
                    break
            if b.captcha_visible(page):
                raise Stop("needs_you", "The site asked for a human check after pressing submit, so the application was not sent. Choose Finish in browser.")
        self._shot(app_id, page, "sent")
        if not confirmed:
            raise Stop("unconfirmed", "The submit button was pressed but the site showed no confirmation. Check the last screenshot and your email, then mark the result yourself. The agent will not press it again on its own.")
        with session() as db:
            app = db.get(Application, app_id)
            mark_applied(db, app, by)
            app.agent_message = "Sent and confirmed by the site"
            store.log_event(db, app, "submitted", "The site confirmed the application")
            db.commit()
            store.notify(db, f"sent:{app_id}", "submitted", f"Applied: {app.job.title}, {app.job.company}", "The site confirmed it.", f"/tracker/?id={app_id}")

    @staticmethod
    def _body(frame):
        try:
            return frame.locator("body").inner_text(timeout=1500)
        except PWError:
            return ""

    def _handoff(self, app_id, page):
        ctx = self._load(app_id)
        if not b.login_wall(page):
            frame, form = b.find_form(page)
            used = {}
            for f in form["fields"]:
                base = f"{norm(f['label'])[:120]}|{f['type']}"
                used[base] = used.get(base, 0) + 1
                f["answer"] = map_field(f, ctx["profile"], ctx["verified"], ctx["saved"], ctx["letter"], bool(ctx["resume"]), ctx["letter_ok"])
                if v := ctx["overrides"].get(f"{base}|{used[base]}"):
                    f["answer"] = {"state": "ready", "value": v, "source": "Your answer", "reason": ""}
            self._fill_all(page, frame, form["kind"], form["fields"], ctx, strict=False)
        page.bring_to_front()
        raise Stop("handoff", "The form is open in the agent's browser window. Finish it there and press its submit button, then mark it as applied here.")


def mark_applied(db, app: Application, by: str):
    app.status, app.agent_state, app.submitted_by, app.applied_at = "Applied", "submitted", by, now()
    app.follow_up = (now() + timedelta(days=store.get_setting(db, "schedule")["follow_up_days"])).date()


agent = Agent()


def recover():
    """After a restart: nothing is running, so correct states left behind by a crash."""
    with session() as db:
        for a in db.scalars(select(Application).where(Application.agent_state.in_(["queued", "working", "submitting", "handoff"]))):
            if a.agent_state == "submitting":
                a.agent_state, a.agent_message = "unconfirmed", "The app closed while sending. Check your email before trying again."
            elif a.agent_state == "handoff":
                a.agent_state, a.agent_message = "needs_you", "The browser window was closed. Mark it as applied if you sent it, or open it again."
            else:
                a.agent_state, a.agent_message = "stopped", "The app closed before this finished. Nothing was sent."
