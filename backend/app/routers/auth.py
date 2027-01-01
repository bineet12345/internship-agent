"""One local user. Password hashed with Argon2, session in an HttpOnly cookie, attempts rate limited."""
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..crypto import check_password, hash_password, hash_token, new_token
from ..db import get_db
from ..models import LoginSession, User, now

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE, DAYS = "ia_session", 30
_failures: list[float] = []


class Password(BaseModel):
    password: str = Field(min_length=8, max_length=200)


class ChangePassword(Password):
    current: str


def signed_in(request: Request, db: Session) -> bool:
    token = request.cookies.get(COOKIE)
    row = db.get(LoginSession, hash_token(token)) if token else None
    return bool(row and row.expires_at > now())


def require_user(request: Request, db: Session = Depends(get_db)):
    if not signed_in(request, db):
        raise HTTPException(401, "Sign in to continue.")


def _start(response: Response, db: Session):
    token = new_token()
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now()))
    db.add(LoginSession(token_hash=hash_token(token), expires_at=now() + timedelta(days=DAYS)))
    db.commit()
    response.set_cookie(COOKIE, token, max_age=DAYS * 86400, httponly=True, samesite="strict", path="/")


@router.get("/state")
def state(request: Request, db: Session = Depends(get_db)):
    return {"setup": db.scalar(select(User.id)) is not None, "signed_in": signed_in(request, db)}


@router.post("/setup")
def setup(body: Password, response: Response, db: Session = Depends(get_db)):
    if db.scalar(select(User.id)):
        raise HTTPException(409, "A password is already set. Sign in instead.")
    db.add(User(id=1, password_hash=hash_password(body.password)))
    _start(response, db)
    return {"ok": True}


@router.post("/login")
def login(body: Password, response: Response, db: Session = Depends(get_db)):
    cutoff = time.monotonic() - 300
    _failures[:] = [t for t in _failures if t > cutoff]
    if len(_failures) >= 8:
        raise HTTPException(429, "Too many wrong passwords. Wait five minutes and try again.")
    user = db.scalar(select(User))
    if not user or not check_password(user.password_hash, body.password):
        _failures.append(time.monotonic())
        raise HTTPException(401, "That password is not right.")
    _failures.clear()
    _start(response, db)
    return {"ok": True}


@router.post("/password", dependencies=[Depends(require_user)])
def change(body: ChangePassword, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User))
    if not check_password(user.password_hash, body.current):
        raise HTTPException(400, "The current password is not right.")
    user.password_hash = hash_password(body.password)
    db.execute(delete(LoginSession))
    _start(response, db)
    return {"ok": True}


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    if token := request.cookies.get(COOKIE):
        db.execute(delete(LoginSession).where(LoginSession.token_hash == hash_token(token)))
        db.commit()
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}
