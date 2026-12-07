"""Administrative commands that do not expose privileged public routes."""

import argparse
from getpass import getpass

from pydantic import ValidationError
from sqlalchemy import select

from app.core.database import get_session_factory
from app.models.enums import UserRole
from app.models.user import User
from app.schemas.users import UserCreate
from app.services.auth import register_user


def create_first_admin() -> None:
    with get_session_factory()() as db:
        existing = db.scalar(select(User.id).where(User.role == UserRole.ADMIN).limit(1))
        if existing is not None:
            raise SystemExit("An administrator already exists; use an admin account to manage users.")
        full_name = input("Administrator name: ").strip()
        email = input("Administrator email: ").strip()
        password = getpass("Password (12+ characters): ")
        confirmation = getpass("Confirm password: ")
        if password != confirmation:
            raise SystemExit("Passwords do not match.")
        try:
            details = UserCreate(full_name=full_name, email=email, password=password)
        except ValidationError as exc:
            raise SystemExit(f"Invalid administrator details: {exc}") from exc
        admin = register_user(db, details, role=UserRole.ADMIN)
        print(f"Created administrator account {admin.email} ({admin.id}).")


def main() -> None:
    parser = argparse.ArgumentParser(prog="predictmed")
    parser.add_argument("command", choices=["create-admin"])
    args = parser.parse_args()
    if args.command == "create-admin":
        create_first_admin()


if __name__ == "__main__":
    main()
