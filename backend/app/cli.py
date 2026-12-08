"""Operator commands. Run from backend/ (or inside the backend container):

    python -m app.cli create-admin --email ops@example.org     # password asked for twice
    python -m app.cli reset-password --email someone@example.org
    python -m app.cli has-admin                                # exit 0 if an admin exists
    python -m app.cli seed-demo --email demo.victim@example.org [--samples-dir DIR]

Passwords are read with getpass (never echoed, never taken from the command line, so they do not
end up in the shell history) and must meet the same policy as sign-up. Admin accounts can only be
made here, never through the API.

seed-demo creates a demo VICTIM account and one case built from the forensics samples
(original.png, ela/jpeg_edited.jpg) and a pasted Roman-Urdu message, so the operator console has
data before the live demonstration. It uses only synthetic data.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path
from typing import Optional

from app.auth.passwords import PasswordPolicyError, check_policy
from app.auth.service import AuthService, EmailTaken, normalise_email
from app.runtime import RuntimeNotConfigured, get_runtime

DEFAULT_SAMPLES = Path(__file__).resolve().parents[1] / "forensics_samples"
DEMO_TEXT = (
    "Tum ne meri baat nahi maani. Kal tumhare ghar aa ke dekh lunga, phir pata chalega.\n"
    "Sab ko tumhari tasveerein bhej dunga agar report ki."
)


def _ask_password(email: str) -> str:
    for _ in range(3):
        first = getpass.getpass("New password: ")
        try:
            check_policy(first, email)
        except PasswordPolicyError as exc:
            print(f"  {exc}")
            continue
        if getpass.getpass("Repeat it: ") != first:
            print("  The two passwords differ.")
            continue
        return first
    sys.exit("No valid password given.")


def _runtime():
    try:
        return get_runtime()
    except RuntimeNotConfigured as exc:
        sys.exit(f"The server is not configured: {exc}")


def create_user(email: str, role: str) -> int:
    runtime = _runtime()
    try:
        email = normalise_email(email)
    except ValueError as exc:
        sys.exit(str(exc))
    with runtime.session_factory() as session:
        if AuthService(session).find_user(email) is not None:
            print(f"An account for {email} already exists (use reset-password to change it).")
            return 1
    password = _ask_password(email)
    try:
        with runtime.session_factory.begin() as session:
            AuthService(session).create_user(email, password, role=role)
    except EmailTaken:
        print(f"An account for {email} already exists.")
        return 1
    print(f"Created {role} account {email}.")
    return 0


def reset_password(email: str) -> int:
    runtime = _runtime()
    with runtime.session_factory.begin() as session:
        service = AuthService(session)
        user = service.find_user(email)
        if user is None:
            print("No account with this email.")
            return 1
        service.set_password(user, _ask_password(user.email))
    print("Password changed; every session of this account was signed out.")
    return 0


def has_admin() -> int:
    with _runtime().session_factory() as session:
        return 0 if AuthService(session).admin_exists() else 1


def seed_demo(email: str, samples_dir: Optional[str]) -> int:
    from app.api.evidence import process_evidence
    from app.auth.deps import CurrentUser

    folder = Path(samples_dir) if samples_dir else DEFAULT_SAMPLES
    files = [folder / "original.png", folder / "ela" / "jpeg_edited.jpg"]
    missing = [str(f) for f in files if not f.is_file()]
    if missing:
        sys.exit(f"Sample files not found: {', '.join(missing)} (use --samples-dir)")
    runtime = _runtime()
    email = normalise_email(email)
    with runtime.session_factory() as session:
        existing = AuthService(session).find_user(email)
        user_id = existing.id if existing else None
        role = existing.role if existing else "victim"
    if existing is not None and role != "victim":
        sys.exit(f"{email} is an {role} account; seed-demo needs a victim account.")
    if existing is None:
        if create_user(email, "victim") != 0:
            return 1
        with runtime.session_factory() as session:
            user_id = AuthService(session).find_user(email).id
    user = CurrentUser(id=user_id, email=email, role="victim")

    from fastapi import HTTPException

    case_id = None
    items = [(p.read_bytes(), p.suffix.lower(), p.name) for p in files]
    items.append((DEMO_TEXT.encode("utf-8"), ".txt", "pasted text"))
    for content, extension, name in items:
        try:
            result = process_evidence(runtime, user, content, extension, name, case_id)
        except HTTPException as exc:
            sys.exit(f"{name}: {exc.detail}")
        case_id = result["case_id"]
        print(f"  {name:22} stored; ledger verified={result['ledger']['verified']}, "
              f"severity={result['severity']['level']}, anchor={result['anchor']['status']}")
    print(f"Demo case {case_id} created for {email}.")
    return 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("create-admin", "reset-password", "seed-demo"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--email", required=True)
        if name == "seed-demo":
            cmd.add_argument("--samples-dir", help="folder with original.png and ela/")
    sub.add_parser("has-admin")
    args = parser.parse_args(argv)
    if args.command == "create-admin":
        return create_user(args.email, "admin")
    if args.command == "reset-password":
        return reset_password(args.email)
    if args.command == "has-admin":
        return has_admin()
    return seed_demo(args.email, args.samples_dir)


if __name__ == "__main__":
    sys.exit(main())
