import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..forms.mapper import FORBIDDEN, norm
from ..models import Application, Profile, Resume, SavedAnswer, now
from ..services import discovery, resumes, store
from ..services import resume_parser as rp
from ..services.profile_schema import FIELDS, KINDS, all_skills, clean
from ..services.skills import SKILLS

router = APIRouter(prefix="/api", tags=["profile"])


def profile_out(p: Profile) -> dict:
    filled = [k for k in KINDS if p.data.get(k)]
    year, sem = rp.study_position(p.data.get("degree", ""), p.data.get("graduation_year", ""))
    hint = ""
    if year and p.data.get("year") and re.search(r"\d", year).group() not in p.data["year"]:
        hint = f"Going by your graduation year you may now be in {year}, semester {sem}. Update it if that is right."
    return {"data": p.data, "verified": p.verified, "version": p.version, "updated_at": p.updated_at, "study_hint": hint,
            "unconfirmed": [k for k in filled if k not in p.verified], "empty": [k for k in KINDS if not p.data.get(k)], "recognised_skills": sorted(all_skills(p.data))}


def save(db: Session, p: Profile, changes: dict, verify: bool):
    """The single way the master profile changes: save, mark verified, rescore every internship."""
    changes = clean(changes)
    p.data = {**p.data, **changes}
    keep = set(p.verified) - set(changes)
    p.verified = sorted(k for k in (keep | set(changes) if verify else keep) if p.data.get(k))
    p.version += 1
    p.updated_at = now()
    db.commit()
    return discovery.rescore(db)


@router.get("/profile")
def get_profile(db: Session = Depends(get_db)):
    return profile_out(store.get_profile(db)) | {"fields": [dict(zip(("key", "label", "kind", "section"), f)) for f in FIELDS], "skill_names": sorted(SKILLS)}


class ProfileChange(BaseModel):
    data: dict


@router.put("/profile")
def put_profile(body: ProfileChange, db: Session = Depends(get_db)):
    """Anything you type yourself counts as verified."""
    p = store.get_profile(db)
    if (e := body.data.get("email")) and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", e.strip()):
        raise HTTPException(422, "That email address does not look right.")
    for k in ("linkedin", "github", "portfolio", "leetcode"):
        if (v := (body.data.get(k) or "").strip()) and not v.startswith("http"):
            body.data[k] = "https://" + v
    n = save(db, p, body.data, True)
    return profile_out(p) | {"rescored": n}


class Keys(BaseModel):
    keys: list[str]


@router.post("/profile/confirm")
def confirm(body: Keys, db: Session = Depends(get_db)):
    p = store.get_profile(db)
    p.verified = sorted(set(p.verified) | {k for k in body.keys if p.data.get(k)})
    p.version += 1
    db.commit()
    return profile_out(p)


# ---- resumes ----

def resume_out(r: Resume, db: Session) -> dict:
    return {"id": r.id, "label": r.label, "filename": r.filename, "roles": r.roles, "warnings": r.warnings, "parsed_by": r.parsed_by, "is_default": r.is_default, "created_at": r.created_at,
            "skills": sorted(all_skills(r.parsed)), "used": len(list(db.scalars(select(Application.id).where(Application.resume_id == r.id))))}


@router.get("/resumes")
def list_resumes(db: Session = Depends(get_db)):
    return [resume_out(r, db) for r in db.scalars(select(Resume).where(~Resume.archived).order_by(Resume.created_at.desc()))]


@router.post("/resumes")
def upload(file: UploadFile = File(), label: str = Form(""), db: Session = Depends(get_db)):
    data = file.file.read(rp.MAX_BYTES + 1)
    try:
        r = resumes.add(db, data, re.sub(r"[^\w .()\-]", "_", file.filename or "resume.pdf"), label)
    except rp.ResumeError as e:
        raise HTTPException(422, str(e)) from e
    p = store.get_profile(db)
    filled = False
    if not any(p.data.values()):  # first resume: fill the empty profile, leave every field unconfirmed
        save(db, p, r.parsed, False)
        filled = True
    return {"resume": resume_out(r, db), "filled_profile": filled, "changes": [] if filled else rp.diff(p.data, r.parsed)}


def find(db: Session, rid: int) -> Resume:
    r = db.get(Resume, rid)
    if not r or r.archived:
        raise HTTPException(404, "That resume no longer exists.")
    return r


@router.get("/resumes/{rid}/changes")
def changes(rid: int, against: int = 0, db: Session = Depends(get_db)):
    """Differences from the master profile, or from another resume version."""
    r = find(db, rid)
    return rp.diff(find(db, against).parsed if against else store.get_profile(db).data, r.parsed)


class Apply(BaseModel):
    fields: list[str]
    mode: str = "merge"  # merge keeps items the new resume left out; replace drops them


@router.post("/resumes/{rid}/apply")
def apply_changes(rid: int, body: Apply, db: Session = Depends(get_db)):
    """Copy chosen fields into the master profile. Nothing is copied without being chosen."""
    r, p = find(db, rid), store.get_profile(db)
    out = {}
    for k in body.fields:
        v = r.parsed.get(k)
        if not v:
            continue
        if isinstance(v, list) and body.mode == "merge":
            new = {rp._norm(x): x for x in v}
            merged = [new.pop(rp._norm(x), None) or x for x in p.data[k]]
            for m, old in zip(merged, p.data[k]):
                if isinstance(m, dict) and m is not old:
                    for f, val in old.items():
                        m[f] = m.get(f) or val
            v = merged + list(new.values())
        out[k] = v
    n = save(db, p, out, True)
    return profile_out(p) | {"rescored": n}


class ResumeChange(BaseModel):
    label: str | None = None
    roles: list[str] | None = None
    is_default: bool | None = None


@router.patch("/resumes/{rid}")
def edit_resume(rid: int, body: ResumeChange, db: Session = Depends(get_db)):
    r = find(db, rid)
    if body.label and body.label.strip():
        r.label = body.label.strip()[:200]
    if body.roles is not None:
        r.roles = body.roles
    if body.is_default:
        for x in db.scalars(select(Resume)):
            x.is_default = x.id == rid
    db.commit()
    return resume_out(r, db)


@router.delete("/resumes/{rid}")
def remove_resume(rid: int, db: Session = Depends(get_db)):
    """Hidden, not erased, so the tracker still knows which version each application used."""
    r = find(db, rid)
    r.archived, was_default, r.is_default = True, r.is_default, False
    db.commit()
    if was_default and (n := db.scalar(select(Resume).where(~Resume.archived).order_by(Resume.created_at.desc()))):
        n.is_default = True
        db.commit()
    return {"ok": True}


@router.get("/resumes/{rid}/file")
def download(rid: int, db: Session = Depends(get_db)):
    r = db.get(Resume, rid)
    if not r:
        raise HTTPException(404, "That resume no longer exists.")
    return Response(resumes.file_bytes(r), media_type=r.mime, headers={"Content-Disposition": f'attachment; filename="{r.filename.encode("ascii", "replace").decode()}"'})


# ---- saved answers ----

class Answer(BaseModel):
    question: str
    answer: str


def save_answer(db: Session, question: str, answer: str):
    if re.search(FORBIDDEN, question, re.I):
        raise HTTPException(422, "Passwords, ID numbers, bank details and codes are never saved.")
    row = next((a for a in db.scalars(select(SavedAnswer)) if norm(a.question) == norm(question)), None)
    if row:
        row.answer, row.updated_at = answer, now()
    else:
        db.add(SavedAnswer(question=question[:500], answer=answer))
    db.commit()


@router.get("/answers")
def answers(db: Session = Depends(get_db)):
    return [{"id": a.id, "question": a.question, "answer": a.answer} for a in db.scalars(select(SavedAnswer).order_by(SavedAnswer.question))]


@router.post("/answers")
def add_answer(body: Answer, db: Session = Depends(get_db)):
    if not body.question.strip() or not body.answer.strip():
        raise HTTPException(422, "Fill in both the question and the answer.")
    save_answer(db, body.question.strip(), body.answer.strip())
    return {"ok": True}


@router.delete("/answers/{aid}")
def delete_answer(aid: int, db: Session = Depends(get_db)):
    if a := db.get(SavedAnswer, aid):
        db.delete(a)
        db.commit()
    return {"ok": True}
