"""Account admin from the server's command line.

  python -m server.manage create-user --email you@example.com --name "Your name" --plan elite --admin
  python -m server.manage set-plan --email someone@example.com --plan pro
  python -m server.manage reset-password --email you@example.com
  python -m server.manage list
"""
import argparse
import getpass
import sys

from .auth import EMAIL_RE, hash_password, password_ok
from .config import settings
from .db import DB, PLANS


def ask_password():
    while True:
        pw = getpass.getpass("Password: ")
        if not password_ok(pw):
            print("Needs 8+ characters with a letter, a number and a symbol.")
            continue
        if getpass.getpass("Repeat: ") != pw:
            print("Passwords don't match.")
            continue
        return pw


def main(argv=None):
    p = argparse.ArgumentParser(prog="python -m server.manage")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--phone", default="")
    c.add_argument("--plan", choices=PLANS, default="free")
    c.add_argument("--admin", action="store_true")
    s = sub.add_parser("set-plan")
    s.add_argument("--email", required=True)
    s.add_argument("--plan", choices=PLANS, required=True)
    s.add_argument("--admin", choices=["yes", "no"])
    r = sub.add_parser("reset-password")
    r.add_argument("--email", required=True)
    sub.add_parser("list")
    a = p.parse_args(argv)
    db = DB(settings.db_path)
    if a.cmd == "create-user":
        if not EMAIL_RE.match(a.email):
            sys.exit("Invalid email")
        if db.by_email(a.email):
            sys.exit("That email already has an account")
        db.create_user(a.email, a.name, a.phone, hash_password(ask_password()), a.plan, a.admin)
        print(f"Created {a.email} ({a.plan}{', admin' if a.admin else ''})")
    elif a.cmd == "set-plan":
        n = db.set_plan(a.email, a.plan, None if a.admin is None else a.admin == "yes")
        print("Updated" if n else "No such user")
    elif a.cmd == "reset-password":
        n = db.set_password(a.email, hash_password(ask_password()))
        print("Password changed" if n else "No such user")
    else:
        for u in db.all():
            print(f"{u['id']:>4}  {u['email']:<36} {u['plan']:<6} {'admin' if u['is_admin'] else ''}")


if __name__ == "__main__":
    main()
