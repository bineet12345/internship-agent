"""Decides what goes in each form field, and says where every answer came from.

States: ready (from verified data), review (a draft or an inferred choice to look at),
needs_input (required, no trustworthy answer), blank (optional, left empty), manual (only you may do it).
"""
import re
from difflib import SequenceMatcher

from pydantic import BaseModel

from ..services import letters, llm
from ..services import skills as sk
from ..services.profile_schema import LABELS, all_skills, short_title

# Never filled, never stored, whoever asks.
FORBIDDEN = r"password|passcode|\botp\b|one[- ]time|aadha?ar|\bpan\b( (card|number|no))?|passport|driving licen|voter id|bank account|account number|ifsc|\bupi\b|credit card|debit card|\bcvv\b|social security|\bssn\b|captcha"
# Only filled from an answer you saved yourself.
SENSITIVE = (r"gender|\bsex\b|pronoun|date of birth|\bdob\b|birth ?date|\bage\b|caste|categor(y|ies) \(|reservation|religio|disabilit|differently[- ]abled|veteran|race\b|ethnic|sexual|marital|nationality|citizen"
             r"|visa|sponsor|work authori|legally authori|criminal|convict|medical|health|salary|ctc|stipend expect|expected (stipend|pay|compensation)|family income|father|mother|parent|guardian|emergency contact|blood group")
CONSENT = r"i (hereby )?(agree|declare|certify|confirm|consent|acknowledge|accept|understand)|terms (and|&) conditions|privacy (policy|notice)|declaration"
CONSENT_TEXT = r"terms (and|&) conditions|privacy (policy|notice)|i (hereby )?(agree|declare|consent|certify|accept)"

# First match wins, so specific patterns come before general ones.
RULES: list[tuple[str, str]] = [
    (r"^(?!.*(%|percent|marks|score|cgpa|grade|result)).*\b(high school|secondary|10th|12th|tenth|twelfth|class x|class xii|hsc|ssc|previous)\b.*\b(school|board|college|name|year|stream|institut\w+|subjects?)\b", "skip_names"),
    (r"(father|mother|parent|guardian|company|project|reference|referr\w+|emergency|recruiter)'?s?\b.{0,12}\bname", "skip_names"),
    (r"^first ?name|given name|first name", "first_name"), (r"^last ?name|surname|family name|last name", "last_name"), (r"middle name", "blank"),
    (r"full ?name|your name|^name\b|name of (the )?(candidate|applicant|student)|candidate('s)? name|applicant('s)? name|student('s)? name|^name$|legal name|preferred name", "full_name"),
    (r"e-?mail", "email"), (r"(phone|mobile|contact|whats ?app|cell)( ?(number|no\.?|num))?|telephone", "phone"),
    (r"linked ?in", "linkedin"), (r"git ?hub", "github"), (r"leet ?code|coding profile|codeforces|hackerrank|competitive programming profile", "leetcode"),
    (r"portfolio|personal (web)?site|^website|other website|personal url", "portfolio"),
    (r"(10th|tenth|class x\b|ssc|matric\w*|secondary school).{0,25}(%|percent\w*|marks|score|cgpa|grade|result)?", "tenth"), (r"(12th|twelfth|class xii|hsc|higher secondary|intermediate|diploma).{0,25}(%|percent\w*|marks|score|cgpa|grade|result)?", "twelfth"),
    (r"\bcgpa\b|\bgpa\b|aggregate|current (percentage|score)|academic score", "cgpa"),
    (r"(graduat\w+|pass\w*[- ]?out|passing|completion|batch).{0,14}(year|batch|date)?|year of (graduation|passing|completion)|^batch", "graduation_year"),
    (r"semester", "semester"), (r"(current |present )?year of (study|college|degree)|(current|present|which|study|academic|college) year|^year$|what year are you|year are you in", "year"),
    (r"branch|stream|speciali[sz]ation|discipline|major|department|field of study", "branch"),
    (r"(college|university|institut\w+|school|campus).{0,20}(name)?|name of (the |your )?(college|university|institut\w+)", "college"),
    (r"degree|course|qualification|education(al)? (level|background)|programme?$|highest education", "degree"),
    (r"(current |present )?(location|city|address|place|residence)|where (are you|do you) (currently )?(based|live|located)", "location"),
    (r"(programming|coding) languages?", "languages"), (r"(technical |key |primary |relevant |top )?skills?|tech(nical)? stack|technologies|tools (you|and)|frameworks?", "skills"),
    (r"certificat", "certifications"), (r"achievement|award|honou?r", "achievements"), (r"extra[- ]?curricular|position of responsibility|activities|volunteer", "activities"),
    (r"cover letter|motivation letter|letter of (interest|motivation)", "letter"),
    (r"(describe|tell|explain|best|recent|relevant|link|details?|about|list|any|your)?.{0,30}\bprojects?\b", "projects"),
    (r"(work|internship|previous|prior|relevant|past|professional|research)? ?(experience|internships?)\b", "experience"),
    (r"about (yourself|you)|introduce yourself|^bio|brief (intro|summary)|profile summary|^summary", "summary"),
    (r"(current|recent|present) (company|employer|organi[sz]ation)|^company$|^org(anization)?$", "company"), (r"(current|recent) (title|role|designation)|^job title", "job_title"),
]
OPINION = r"why|what (excites|motivates|interests|makes|do you)|how (would|did|do|have)|describe (a|your|how)|tell us|share|explain|in your own words|\?$"


class DraftAnswers(BaseModel):
    class Item(BaseModel):
        number: int
        answer: str
        based_on: str

    answers: list[Item]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", s.lower())).strip()


def result(state, value="", source="", reason=""):
    return {"state": state, "value": value, "source": source, "reason": reason}


def profile_value(key: str, p: dict, label: str, ftype: str):
    """(value, source field) for one rule key."""
    names = p["full_name"].split()
    if key == "first_name":
        return (names[0] if names else ""), "full_name"
    if key == "last_name":
        return (names[-1] if len(names) > 1 else ""), "full_name"
    if key == "phone":
        digits = re.sub(r"\D", "", p["phone"])
        if re.search(r"10[- ]?digit|without (country code|\+?91)", label, re.I) or ftype == "number":
            return digits[-10:], "phone"
        return p["phone"], "phone"
    if key in ("languages", "certifications", "achievements", "activities"):
        sep = ", " if key == "languages" else "\n" if ftype == "textarea" else "; "
        return sep.join(p[key]), key
    if key == "skills":
        return ", ".join(dict.fromkeys(p["languages"] + p["frameworks"] + p["skills"])), "skills"
    if key == "projects":
        if re.search(r"link|url|github|repo", label, re.I):
            return next((x["link"] for x in p["projects"] if x["link"]), ""), "projects"
        if ftype == "textarea":
            return "\n\n".join(f"{x['title']}\n{x['details']}" + (f"\n{x['link']}" if x["link"] else "") for x in p["projects"][:3]), "projects"
        return "; ".join(short_title(x) for x in p["projects"]), "projects"
    if key == "experience":
        if ftype == "textarea":
            return "\n\n".join(f"{x['title']}, {x['company']} ({x['dates']})\n{x['details']}" for x in p["experience"]), "experience"
        return "; ".join(f"{x['title']}, {x['company']} ({x['dates']})" for x in p["experience"]), "experience"
    if key in ("company", "job_title"):
        now_ = next((x for x in p["experience"] if "present" in x["dates"].lower()), None)
        return (now_["company" if key == "company" else "title"] if now_ else ""), "experience"
    return p.get(key, ""), key


ORD = {"1": ("1st", "first", "i"), "2": ("2nd", "second", "ii"), "3": ("3rd", "third", "iii"), "4": ("4th", "fourth", "iv", "final"), "5": ("5th", "fifth", "v"), "6": ("6th", "sixth", "vi"), "7": ("7th", "seventh", "vii"), "8": ("8th", "eighth", "viii")}


def pick_option(key: str, value: str, options: list[str]) -> str | None:
    """The option that means the same as `value`, or None when unsure."""
    if not value or not options:
        return None
    nv, by = norm(value), {norm(o): o for o in options}
    if nv in by:
        return by[nv]
    if key in ("year", "semester"):
        d = re.search(r"\d", value)
        if d:
            hits = [o for o in options if set(norm(o).split()) & {d.group(), *ORD.get(d.group(), ())}]
            return hits[0] if len(hits) == 1 else None
    if key in ("cgpa", "tenth", "twelfth"):
        num = re.search(r"\d+(?:\.\d+)?", value)
        hits = [o for o in options if num and in_range(float(num.group()), o)]
        return hits[0] if len(hits) == 1 else None
    if key == "graduation_year":
        hits = [o for o in options if value in o]
        return hits[0] if len(hits) == 1 else None
    same = {"btech": r"b ?tech|be btech|btech be|bachelor of (technology|engineering)|bachelors?\b", "information technology": r"^it$|information tech\w*|cs ?it|cse ?it|computer science (and|or)? ?(it|information technology)"}
    for canon, pat in same.items():
        if nv == canon:
            hits = [o for o in options if re.search(pat, norm(o)) and not re.search(r"master|mtech|other|no degree", norm(o))]
            if len(hits) == 1:
                return hits[0]
    hits = [o for n, o in by.items() if len(n) > 2 and re.search(rf"\b{re.escape(n)}\b", nv) or len(nv) > 2 and re.search(rf"\b{re.escape(nv)}\b", n)]
    return hits[0] if len(hits) == 1 else None


def in_range(x: float, option: str) -> bool:
    nums = [float(n) for n in re.findall(r"\d+(?:\.\d+)?", option)]
    low = option.lower()
    if len(nums) >= 2:
        return nums[0] <= x <= nums[1]
    if len(nums) == 1:
        if re.search(r"above|more|greater|\+|>|over|higher|least", low):
            return x > nums[0] if re.search(r"above|more|greater|>(?!=)|over", low) and "equal" not in low and "and above" not in low and "or above" not in low else x >= nums[0]
        if re.search(r"below|less|under|<", low):
            return x < nums[0]
        return x == nums[0]
    return False


def saved_answer(label: str, saved: list[tuple[str, str]]) -> str | None:
    n = norm(label)
    if not n:
        return None
    best = max(saved, key=lambda s: SequenceMatcher(None, norm(s[0]), n).ratio(), default=None)
    if not best:
        return None
    a = norm(best[0])
    if a == n:
        return best[1]
    # Near-identical wording only, and never when one of them has a "not" or different numbers.
    strict = SequenceMatcher(None, a, n).ratio() >= .92 and re.findall(r"\d+|\bnot?\b", a) == re.findall(r"\d+|\bnot?\b", n)
    return best[1] if strict else None


def fit_options(f: dict, key: str, value: str) -> str | None:
    return pick_option(key, value, f["options"]) if f["options"] else value


def map_field(f: dict, profile: dict, verified: set[str], saved: list[tuple[str, str]], letter: str | None, has_resume: bool, letter_ok: bool = True) -> dict:
    label, ftype = f["label"], f["type"]
    missing = lambda why: result("needs_input" if f["required"] else "blank", reason=why)
    if re.search(FORBIDDEN, label, re.I) or ftype == "password":
        return result("manual", reason="The agent never handles passwords, ID numbers, bank details or codes. Type this yourself in the browser.")
    if ftype == "file":
        if re.search(r"cover|motivation", label, re.I):
            return result("ready" if letter_ok else "review", "letter", "Cover letter PDF") if letter else missing("Create a cover letter for this internship first.")
        if re.search(r"resume|\bcv\b|curriculum|^file$|attach|upload", label, re.I) and not re.search(r"transcript|photo|marksheet|certificate|id card|portfolio", label, re.I):
            return result("ready", "resume", "Resume file") if has_resume else result("needs_input", reason="Upload a resume in Resume Manager first.")
        return result("manual" if f["required"] else "blank", reason="This asks for a document the agent does not have. Attach it yourself.")
    if ftype == "unsupported":
        return result("manual" if f["required"] else "blank", reason=f"The agent cannot fill this kind of question ({f.get('help') or 'special control'}).")
    if (ans := saved_answer(label, saved)) is not None:
        if f["options"]:
            chosen = [pick_option("", a, f["options"]) for a in (ans.split("\n") if ftype == "checkboxes" else [ans])]
            if all(chosen):
                return result("ready", "\n".join(chosen), "Your saved answer")
        else:
            return result("ready", ans, "Your saved answer")
    if ftype == "checkbox" or re.search(CONSENT, label, re.I):
        if ftype in ("checkbox", "checkboxes", "radio"):
            return missing("This is a declaration or consent. Read it on the form and decide yourself.")
    if re.search(CONSENT_TEXT, " ".join(f["options"]), re.I):
        return missing("This is a declaration or consent. Read it on the form and decide yourself.")
    if re.search(SENSITIVE, label, re.I):
        return missing("Personal question. The agent does not guess these. Answer it here, and save it if you want it reused.")
    if not label:
        return missing("The form gives this box no label.")

    if ftype == "checkboxes" and not re.search(r"\b(not|never|haven'?t|don'?t|learn|interested|prefer)\b", label, re.I):
        known = [o for o in f["options"] if set(sk.canonical(o)) & set(sk.SKILLS)]
        if len(known) >= 2 and len(known) * 2 >= len(f["options"]):
            have = all_skills(profile)
            if chosen := [o for o in known if set(sk.canonical(o)) & have]:
                return result("review", "\n".join(chosen), "Your skills", "Chosen by comparing the options with your skills.")

    key = next((k for pat, k in RULES if re.search(pat, label.strip(), re.I)), None)
    long_question = len(label.split()) > 12 or re.search(OPINION, label, re.I)
    if key == "skip_names" or key == "blank":
        return missing("Not part of your profile.")
    if key == "letter":
        return result("ready" if letter_ok else "review", letter, "Cover letter") if letter else missing("Create a cover letter for this internship first.")
    simple = key in {"email", "phone", "linkedin", "github", "leetcode", "cgpa", "graduation_year", "semester", "portfolio", "full_name", "first_name", "last_name", "year", "college", "branch", "degree", "location"}
    if re.search(r"\b(rate|rating|scale|how many|number of|willing|able to|available|availability|comfortable|do you have|have you|are you|can you|will you|relocat\w*|notice|join\w*|start date|reference|referr\w+|hear about)\b", label, re.I) and not (simple and re.search(r"year|semester|based|located", label, re.I)):
        key = None  # a yes/no, rating or availability question, whatever noun it mentions
    if key and not (long_question and not simple):
        value, field = profile_value(key, profile, label, ftype)
        if not value:
            return missing(f"Your profile has no {LABELS.get(field, field).lower()} yet.")
        if ftype == "checkboxes":
            have = all_skills(profile) if key in ("skills", "languages") else set()
            chosen = [o for o in f["options"] if set(sk.canonical(o)) & have] if have else [x for x in [pick_option(key, value, f["options"])] if x]
            if not chosen:
                return missing("None of the options matches your profile.")
            return result("review", "\n".join(chosen), LABELS[field], "Chosen by comparing the options with your skills.")
        if f["options"]:
            chosen = pick_option(key, value, f["options"])
            if not chosen:
                return missing(f'Your profile says "{value}", but no option clearly matches.')
            value = chosen
        if ftype == "number" and not re.fullmatch(r"\d+(\.\d+)?", value):
            num = re.search(r"\d+(\.\d+)?", value)
            value = num.group() if num else ""
        if ftype == "date":
            return missing("The form wants an exact date.")
        if field not in verified:
            return result("review", value, LABELS[field], "From your profile, but you have not confirmed this field there yet.")
        return result("ready", value, LABELS[field])
    return missing("The agent has no verified answer for this.")


def draft_open_questions(fields: list[dict], answers: dict, profile: dict, job) -> None:
    """AI drafts for open questions, always marked for review. Personal and factual gaps are never sent."""
    todo = [f for f in fields if f["type"] in ("textarea", "text") and answers[f["id"]]["state"] in ("needs_input", "blank") and re.search(OPINION, f["label"], re.I)
            and not re.search(SENSITIVE + "|" + FORBIDDEN + "|" + CONSENT, f["label"], re.I) and not re.search(r"hear about|referr|notice|available|availability|when can|how many|salary|stipend", f["label"], re.I)]
    if not todo or not llm.available():
        return
    listed = "\n".join(f"{i}. {f['label'][:500]}" + (f" ({f['help']} characters)" if f["help"].startswith("max") else "") for i, f in enumerate(todo, 1))
    try:
        r = llm.ask("You draft answers to internship application questions for a student. Use only the facts given. If the facts do not answer a question, return an empty answer for it. Never invent experience, numbers, "
                    "opinions about personal circumstances, dates or availability. First person, specific, plain, 60 to 120 words unless a limit is given. In based_on name the fact used.",
                    f"Role: {job.title} at {job.company}\n{llm.untrusted(job.description, 5000)}\n\nFacts:\n{letters.facts(profile)}\n\nQuestions from the form:\n{llm.untrusted(listed, 6000)}", DraftAnswers, 3000)
    except llm.LLMError as e:
        for f in todo:
            answers[f["id"]]["reason"] += f" (AI draft not available: {e})"
        return
    for item in r.answers:
        if 1 <= item.number <= len(todo) and item.answer.strip():
            f = todo[item.number - 1]
            limit = re.search(r"max (\d+)", f["help"])
            text = item.answer.strip()[: int(limit.group(1)) if limit else 3000]
            flags = letters.check(text, profile, job)
            answers[f["id"]] = result("review", text, "AI draft", "Read this before approving." + (" " + " ".join(flags) if flags else ""))
