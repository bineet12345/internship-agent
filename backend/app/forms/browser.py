"""Low-level page work: find the form, fill one field, read it back, press the right button."""
import re
from pathlib import Path

from playwright.sync_api import Error as PWError
from playwright.sync_api import Frame, Page

from .mapper import norm, pick_option

SCAN = (Path(__file__).parent / "scan.js").read_text(encoding="utf-8")
SUBMIT = re.compile(r"^\s*(submit( (your )?(application|form|response))?|apply( now)?|send( application)?|finish|complete application)\s*$", re.I)
NEXT = re.compile(r"^\s*(next( step)?|continue|save (and|&) continue|proceed)\s*[→>»]?\s*$", re.I)
APPLY = re.compile(r"^\s*(apply( now| here| online)?|apply (for|to) (this|the) (job|role|position|internship)|i'?m interested|start application)\s*[→>»]?\s*$", re.I)
DONE = re.compile(r"(your )?response has been recorded|thank(s| you) for (applying|your (application|interest|submission|response))|application (has been |was )?(successfully )?(submitted|received|sent)|successfully (submitted|applied)|we('ve| have) received your (application|response|submission)|submission (received|successful)", re.I)


class FillError(RuntimeError):
    pass


def captcha_visible(page: Page) -> bool:
    """A challenge the person must solve. Invisible score-only badges do not count."""
    for f in page.frames:
        try:
            if re.search(r"recaptcha/(api2|enterprise)/(anchor|bframe)|hcaptcha\.com|challenges\.cloudflare\.com|arkoselabs|funcaptcha", f.url):
                box = f.frame_element().bounding_box()
                if box and box["width"] > 100 and box["height"] > 50 and "size=invisible" not in f.url:
                    return True
        except PWError:
            continue
    try:
        return bool(re.search(r"verify (that )?you are (a )?human|checking your browser|are you a robot|unusual traffic", page.locator("body").inner_text(timeout=3000)[:3000], re.I))
    except PWError:
        return False


def login_wall(page: Page) -> bool:
    if re.search(r"accounts\.google\.com|/login\b|/signin\b|/sign-in\b|login\.microsoftonline", page.url):
        return True
    return page.locator("input[type=password]:visible").count() > 0


def scan(page: Page) -> tuple[Frame, dict]:
    """Scan every frame and keep the one holding the largest form."""
    best, found = page.main_frame, {"kind": "html", "fields": []}
    for f in page.frames:
        try:
            r = f.evaluate(SCAN)
        except PWError:
            continue
        if len(r["fields"]) > len(found["fields"]):
            best, found = f, r
    return best, found


def find_form(page: Page) -> tuple[Frame, dict]:
    frame, form = scan(page)
    enough = lambda fm: fm["kind"] == "google" and fm["fields"] or len(fm["fields"]) >= 2
    if not enough(form):
        for role in ("link", "button"):
            b = page.get_by_role(role, name=APPLY)
            if b.count():
                before = len(page.context.pages)
                b.first.click(timeout=8000)
                page.wait_for_timeout(1500)
                if len(page.context.pages) > before:  # opened in a new tab: continue there, in this tab
                    new = page.context.pages[-1]
                    new.wait_for_load_state("domcontentloaded")
                    url = new.url
                    new.close()
                    page.goto(url, wait_until="domcontentloaded")
                settle(page)
                frame, form = scan(page)
                break
    return frame, form


def settle(page: Page):
    try:
        page.wait_for_load_state("networkidle", timeout=6000)
    except PWError:
        pass
    page.wait_for_timeout(300)


def signature(fields: list[dict]) -> list:
    """Identifies the questions, so an approved plan is never sent to a changed form."""
    return [[norm(f["label"]), f["type"], bool(f["required"]), sorted(f["options"])] for f in fields]


def _by(frame: Frame, i: str):
    return frame.locator(f'[data-ia="{i}"]')


def _tick(loc, on=True):
    try:
        loc.set_checked(on, timeout=1500)
    except PWError:  # styled control: the label is what people click
        loc.evaluate("(e, on) => { if (e.checked !== on) (e.labels && e.labels[0] ? e.labels[0] : e).click(); }", on)


def fill(frame: Frame, kind: str, f: dict, value: str, upload: dict | None = None):
    """Put `value` into one field. Raises FillError with a reason a person can act on."""
    loc, t = _by(frame, f["id"]), f["type"]
    try:
        if t == "file":
            loc.set_input_files(upload, timeout=8000)
        elif t == "radio" or t == "checkboxes":
            wanted = value.split("\n") if t == "checkboxes" else [value]
            if bad := [w for w in wanted if w not in f["options"]]:
                raise FillError(f'"{bad[0]}" is not one of the options.')
            if kind == "google":
                role, attr = ("radio", "data-value") if t == "radio" else ("checkbox", "data-answer-value")
                for o in loc.locator(f'[role="{role}"]').all():
                    name = o.get_attribute(attr) or o.get_attribute("aria-label")
                    is_on = o.get_attribute("aria-checked") == "true"
                    if (name in wanted) != is_on and (t == "checkboxes" or name in wanted):
                        o.click(timeout=4000)
            else:
                for i, name in zip(f["ids"], f["options"]):
                    if t == "checkboxes" or name in wanted:
                        _tick(_by(frame, i), name in wanted)
        elif t == "checkbox":
            _tick(loc, value.lower() in ("yes", "true", "1", "agree"))
        elif t == "select":
            loc.select_option(label=value, timeout=4000)
        elif t == "listbox":
            loc.click(timeout=4000)
            frame.page.wait_for_timeout(350)
            for o in frame.locator('[role="option"]:visible').all():
                if o.get_attribute("data-value") == value:
                    o.click(timeout=4000)
                    break
            else:
                frame.page.keyboard.press("Escape")
                raise FillError(f'"{value}" is not in the list.')
            frame.page.wait_for_timeout(350)
        elif t == "combobox":
            _combobox(frame, loc, value)
        else:
            loc.fill(value, timeout=5000)
            loc.blur()
    except PWError as e:
        raise FillError("The page did not accept this answer.") from e


def _combobox(frame, loc, value):
    loc.click(timeout=4000)
    options = []
    for probe in (value, value.split(",")[0].split(" ")[0], ""):
        loc.fill(probe)
        frame.page.wait_for_timeout(700)
        visible = frame.locator('[role="option"]:visible')
        options = [(o.inner_text() or "").strip() for o in visible.all()[:60]]
        pick = pick_option("", value, options) or (next((o for o in options if o.lower().startswith(value.split(",")[0].lower())), None) if "," in value else None)
        if pick:
            visible.nth(options.index(pick)).click(timeout=4000)
            loc.evaluate("(e, v) => e.setAttribute('data-ia-picked', v)", pick)
            return
    frame.page.keyboard.press("Escape")
    raise FillError("No option in the list clearly matches." + (f" Options: {', '.join(options[:12])}" if options else ""))


def read_back(frame: Frame, kind: str, f: dict) -> str | None:
    """What the field holds now. None when it cannot be read reliably."""
    loc, t = _by(frame, f["id"]), f["type"]
    try:
        if t in ("radio", "checkboxes"):
            if kind == "google":
                role, attr = ("radio", "data-value") if t == "radio" else ("checkbox", "data-answer-value")
                return "\n".join(o.get_attribute(attr) or o.get_attribute("aria-label") for o in loc.locator(f'[role="{role}"][aria-checked="true"]').all())
            return "\n".join(n for i, n in zip(f["ids"], f["options"]) if _by(frame, i).is_checked())
        if t == "checkbox":
            return "yes" if loc.is_checked() else ""
        if t == "select":
            return loc.evaluate("e => e.selectedOptions.length ? e.selectedOptions[0].innerText.replace(/\\s+/g,' ').trim() : ''")
        if t == "listbox":
            return loc.evaluate("e => { const o = e.querySelector('[role=\"option\"][aria-selected=\"true\"]'); return o ? o.getAttribute('data-value') : ''; }")
        if t == "file":
            return loc.evaluate("e => e.files.length ? e.files[0].name : ''") or None
        if t == "combobox":
            return loc.get_attribute("data-ia-picked")
        return loc.input_value()
    except PWError:
        return None


def button(frame: Frame, pattern: re.Pattern):
    for role in ("button", "link") if pattern is not SUBMIT else ("button",):
        for b in frame.get_by_role(role).all():
            try:
                name = (b.inner_text() or "").strip() or b.get_attribute("value") or b.get_attribute("aria-label") or ""
                if pattern.match(name) and b.is_visible():
                    return b
            except PWError:
                continue
    return None
