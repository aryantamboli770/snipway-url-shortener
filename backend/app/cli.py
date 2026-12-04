import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.db.session import async_session_maker, close_db
from app.models.user import User


async def create_admin_user(db: AsyncSession, email: str, password: str) -> User:
    """Create a new admin user or raise ValueError if email already exists."""
    normalized_email = email.strip().lower()
    if "@" not in normalized_email:
        raise ValueError("Invalid email address")
    if not (8 <= len(password) <= 128):
        raise ValueError("Password must be between 8 and 128 characters")

    existing = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError(
            f"User '{normalized_email}' already exists; use promote-admin instead"
        )

    admin = User(
        email=normalized_email,
        password_hash=hash_password(password),
        is_admin=True,
    )
    db.add(admin)
    await db.commit()
    await db.refresh(admin)
    return admin


async def promote_user_to_admin(db: AsyncSession, email: str) -> User:
    """Promote an existing user to admin."""
    normalized_email = email.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if user is None:
        raise ValueError(f"User '{normalized_email}' not found")

    user.is_admin = True
    await db.commit()
    await db.refresh(user)
    return user


def _read_password_securely() -> str:
    """Read password from piped stdin or interactive TTY prompt (never CLI args)."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    return getpass.getpass("Admin password (8-128 chars): ")


async def _run_cli(args: argparse.Namespace) -> int:
    try:
        async with async_session_maker() as session:
            if args.command == "create-admin":
                password = _read_password_securely()
                user = await create_admin_user(session, args.email, password)
                print(f"Created admin user: {user.email} (id={user.id})")
            elif args.command == "promote-admin":
                user = await promote_user_to_admin(session, args.email)
                print(f"Promoted user to admin: {user.email} (id={user.id})")
        return 0
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        await close_db()


def main() -> None:
    parser = argparse.ArgumentParser(description="URL Shortener admin CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    create_parser = subparsers.add_parser("create-admin", help="Create a new admin user")
    create_parser.add_argument("--email", required=True, help="Admin email address")

    promote_parser = subparsers.add_parser(
        "promote-admin", help="Promote an existing user to admin"
    )
    promote_parser.add_argument("--email", required=True, help="Existing user email")

    args = parser.parse_args()
    raise SystemExit(asyncio.run(_run_cli(args)))


if __name__ == "__main__":
    main()
