"""Set a new password for a TradeNova account. Run on the laptop that hosts the database:
    reset_password.ps1   (from the TradeNova folder)
Passwords are stored only as hashes, so the old one cannot be shown: this sets a new one.
Nothing else about the account (trades, settings, watchlist) is touched."""
import sys
from getpass import getpass

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import User
from app.security import pwd

email = input("Account email: ").strip()
with SessionLocal() as db:
    users = db.scalars(select(User).where(func.lower(User.email) == email.lower())).all()
    if not users:
        print("No account with that email. Nothing changed."); sys.exit(1)
    if len(users) > 1:
        print("More than one account matches that email in different letter cases. Nothing changed. Ask Claude for help."); sys.exit(1)
    new = getpass("New password (10+ characters, typing is hidden): ")
    if len(new) < 10:
        print("Too short: the app needs at least 10 characters. Nothing changed."); sys.exit(1)
    if getpass("Type it again: ") != new:
        print("The two passwords do not match. Nothing changed."); sys.exit(1)
    users[0].password_hash = pwd.hash(new)
    db.commit()
    print(f"Done. Password updated for {users[0].email}. You can sign in with it now.")
