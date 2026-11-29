"""Forgot-password by emailed one-time code.
- A 6-digit code is emailed; only its hash is stored. It expires in 10 minutes, allows 5 wrong tries, works once.
- The reply never says whether an email has an account. At most one code per minute and 5 per hour per account.
- Email goes out through the person's own SMTP account (settings in backend/.env). Not set up = a clear message, no fake success."""
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import PasswordReset, User
from .security import pwd

router = APIRouter()
TTL_MIN, MAX_TRIES, COOLDOWN_S, PER_HOUR = 10, 5, 60, 5
NOT_SET_UP = "Email is not set up yet, so codes cannot be sent. Run setup_email.ps1 once, or use reset_password.ps1."
BAD_CODE = "That code is wrong or has expired. Request a new one."


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def email_ready() -> bool:
    return bool(settings.smtp_user and settings.smtp_password)


def _send(to: str, code: str) -> None:
    m = EmailMessage()
    m["Subject"] = "Your TradeNova password reset code"
    m["From"] = settings.smtp_from or settings.smtp_user
    m["To"] = to
    m.set_content(f"Your TradeNova password reset code is {code}\n\nIt expires in {TTL_MIN} minutes and works once. "
                  "If you did not ask for it, ignore this email: your password has not changed.")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as s:
        s.starttls()
        s.login(settings.smtp_user, settings.smtp_password)
        s.send_message(m)


def _user(db: Session, email: str):
    rows = db.scalars(select(User).where(func.lower(User.email) == email.strip().lower())).all()
    return rows[0] if len(rows) == 1 else None


class ForgotIn(BaseModel):
    email: str


class ResetIn(BaseModel):
    email: str
    code: str
    new_password: str = Field(min_length=10)


@router.post("/auth/forgot")
def forgot(b: ForgotIn, db: Session = Depends(get_db)):
    if not email_ready():
        raise HTTPException(503, NOT_SET_UP)
    u = _user(db, b.email)
    if u:
        now = _now()
        recent = db.scalars(select(PasswordReset.created_at).where(PasswordReset.user_id == u.id,
                            PasswordReset.created_at > now - timedelta(hours=1)).order_by(PasswordReset.created_at.desc())).all()
        if not (recent and (now - recent[0]).total_seconds() < COOLDOWN_S) and len(recent) < PER_HOUR:
            code = f"{secrets.randbelow(1_000_000):06d}"
            try:
                _send(u.email, code)
            except Exception as e:  # wrong app password, no internet, blocked port...
                print("Could not send reset email:", type(e).__name__, e)
                raise HTTPException(502, "The email could not be sent. Check the email settings in backend/.env (run setup_email.ps1 again).")
            db.execute(update(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.used == False).values(used=True))  # noqa: E712
            db.add(PasswordReset(user_id=u.id, code_hash=pwd.hash(code), expires_at=now + timedelta(minutes=TTL_MIN), created_at=now))  # explicit UTC, not the DB clock
            db.commit()
    return {"ok": True, "message": f"If that email has an account, a 6-digit code is on its way. It expires in {TTL_MIN} minutes."}


@router.post("/auth/reset")
def reset(b: ResetIn, db: Session = Depends(get_db)):
    u = _user(db, b.email)
    r = db.scalars(select(PasswordReset).where(PasswordReset.user_id == u.id, PasswordReset.used == False,  # noqa: E712
                   PasswordReset.expires_at > _now()).order_by(PasswordReset.id.desc())).first() if u else None
    if not r:
        raise HTTPException(400, BAD_CODE)
    r.attempts += 1
    if r.attempts > MAX_TRIES or not pwd.verify(b.code.strip(), r.code_hash):
        if r.attempts >= MAX_TRIES:
            r.used = True
        db.commit()
        raise HTTPException(400, BAD_CODE)
    u.password_hash = pwd.hash(b.new_password)
    db.execute(update(PasswordReset).where(PasswordReset.user_id == u.id).values(used=True))
    db.commit()
    return {"ok": True}
