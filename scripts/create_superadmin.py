"""Create or promote a Dograh global admin.

    python -m scripts.create_superadmin --email admin@example.com
    python -m scripts.create_superadmin --promote someone@example.com

Creating an account provisions everything a local user needs (organization,
membership, selected organization, default model configuration) by calling
api.services.auth.provisioning.provision_local_user, so this script never
duplicates the signup row sequence.

Both modes are idempotent. Creating an email that already exists promotes it
instead of failing, and promoting an account that is already a global admin is a
no-op. Safe to re-run from a deploy script.

Requires DATABASE_URL in the environment; use scripts/run_create_superadmin.sh
to load api/.env first.
"""

import argparse
import asyncio
import getpass
import sys

# bcrypt refuses passwords longer than 72 bytes.
_BCRYPT_MAX_BYTES = 72
# Mirrors SignupRequest.password_min_length. Move both onto the shared password
# policy module once it exists.
_MIN_PASSWORD_LENGTH = 8


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.create_superadmin",
        description="Create a new global admin, or promote an existing user.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--email",
        help="Email of the account to create as a global admin.",
    )
    mode.add_argument(
        "--promote",
        metavar="EMAIL",
        help="Grant global admin to an account that already exists.",
    )
    parser.add_argument(
        "--password",
        help=(
            "Password for --email. Omit to be prompted, which keeps it out of "
            "your shell history."
        ),
    )
    return parser.parse_args(argv)


def _resolve_password(supplied: str | None) -> str:
    password = supplied
    if password is None:
        password = getpass.getpass("Password: ")
        if password != getpass.getpass("Confirm password: "):
            raise SystemExit("Passwords do not match.")

    if len(password) < _MIN_PASSWORD_LENGTH:
        raise SystemExit(
            f"Password must be at least {_MIN_PASSWORD_LENGTH} characters."
        )
    if len(password.encode("utf-8")) > _BCRYPT_MAX_BYTES:
        raise SystemExit(
            f"Password must be at most {_BCRYPT_MAX_BYTES} bytes; bcrypt "
            "rejects anything longer."
        )
    return password


async def _promote(email: str) -> None:
    from api.db import db_client

    user = await db_client.get_user_by_email(email)
    if user is None:
        raise SystemExit(
            f"No user with email {email}. Use --email to create one instead."
        )

    if user.is_superuser:
        print(f"{email} (id={user.id}) is already a global admin; nothing to do.")
        return

    await db_client.set_user_superuser(user.id, True)
    print(f"Granted global admin to {email} (id={user.id}).")


async def _create(email: str, password: str) -> None:
    from api.constants import AUTH_PROVIDER
    from api.db import db_client
    from api.services.auth.provisioning import provision_local_user
    from api.utils.auth import hash_password

    # Under a hosted provider, identity lives with the provider and
    # _handle_oss_auth is never reached, so an account with a password_hash
    # could not be logged into. Promoting an existing account still works.
    if AUTH_PROVIDER != "local":
        raise SystemExit(
            f"AUTH_PROVIDER is {AUTH_PROVIDER!r}, so a password account cannot "
            "sign in. Create the user in your auth provider, then run this "
            "script with --promote."
        )

    existing = await db_client.get_user_by_email(email)
    if existing is not None:
        print(f"{email} already exists (id={existing.id}); promoting instead.")
        await _promote(email)
        return

    provisioned = await provision_local_user(
        email=email,
        password_hash=hash_password(password),
    )
    user = provisioned.user

    if not provisioned.became_first_superuser:
        # Another superuser already existed, so provisioning left the flag
        # alone. This script's whole purpose is to produce an admin, so set it.
        await db_client.set_user_superuser(user.id, True)

    print(
        f"Created {email} (user_id={user.id}, "
        f"organization_id={provisioned.organization.id}) as a global admin."
    )


async def _run(args: argparse.Namespace) -> None:
    if args.promote:
        if args.password:
            raise SystemExit("--password is not valid with --promote.")
        await _promote(args.promote.strip().lower())
        return

    email = args.email.strip().lower()
    if "@" not in email:
        raise SystemExit(f"{email!r} is not an email address.")
    await _create(email, _resolve_password(args.password))


def main(argv: list[str] | None = None) -> None:
    asyncio.run(_run(_parse_args(argv)))


if __name__ == "__main__":
    sys.exit(main())
