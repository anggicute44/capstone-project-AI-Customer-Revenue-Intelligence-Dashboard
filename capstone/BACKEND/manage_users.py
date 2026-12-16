"""Operator CLI for registering and maintaining V-TEKI accounts."""

import argparse
from getpass import getpass

from argon2 import PasswordHasher
from pydantic import EmailStr, TypeAdapter, ValidationError

from auth_store import (
    ROLES,
    create_user,
    initialize_auth_store,
    set_user_active,
    set_user_role,
    set_user_roles,
)

_email_adapter = TypeAdapter(EmailStr)
_password_hasher = PasswordHasher()


def _validated_email(value: str) -> str:
    try:
        return str(_email_adapter.validate_python(value)).casefold()
    except ValidationError as error:
        raise argparse.ArgumentTypeError("Enter a valid email address.") from error


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    create = commands.add_parser("create", help="Register an account")
    create.add_argument("--email", required=True, type=_validated_email)
    create.add_argument("--role", required=True, choices=sorted(ROLES))

    change_role = commands.add_parser("set-role", help="Change a registered account role")
    change_role.add_argument("--email", required=True, type=_validated_email)
    change_role.add_argument("--role", required=True, choices=sorted(ROLES))

    change_roles = commands.add_parser(
        "set-roles",
        help="Assign multiple dashboard roles to a registered account",
    )
    change_roles.add_argument("--email", required=True, type=_validated_email)
    change_roles.add_argument(
        "--roles",
        required=True,
        nargs="+",
        choices=sorted(ROLES),
    )
    change_roles.add_argument(
        "--default-role",
        choices=sorted(ROLES),
    )

    for action in ("disable", "enable"):
        account_action = commands.add_parser(action)
        account_action.add_argument("--email", required=True, type=_validated_email)

    return parser


def main() -> None:
    arguments = _build_parser().parse_args()
    initialize_auth_store()

    if arguments.command == "create":
        password = getpass("New password (minimum 12 characters): ")
        confirmation = getpass("Confirm password: ")
        if len(password) < 12:
            raise SystemExit("Password must contain at least 12 characters.")
        if password != confirmation:
            raise SystemExit("Passwords do not match.")
        user = create_user(
            arguments.email,
            arguments.role,
            _password_hasher.hash(password),
        )
        print(f"Registered {user.email} with role {user.role}.")
        return

    from auth_store import get_user_by_email

    user = get_user_by_email(arguments.email)
    if user is None:
        raise SystemExit("Account not found.")

    if arguments.command == "set-role":
        changed = set_user_role(user.user_id, arguments.role)
        action = f"Assigned role {arguments.role} to {user.email}."
    elif arguments.command == "set-roles":
        default_role = arguments.default_role or (
            user.role
            if user.role in arguments.roles
            else arguments.roles[0]
        )
        if default_role not in arguments.roles:
            raise SystemExit("The default role must be included in --roles.")
        changed = set_user_roles(
            user.user_id,
            arguments.roles,
            default_role=default_role,
        )
        roles = ", ".join(arguments.roles)
        action = f"Assigned roles {roles} to {user.email}."
    else:
        is_active = arguments.command == "enable"
        changed = set_user_active(user.user_id, is_active)
        action = f"Account {user.email} {'enabled' if is_active else 'disabled'}."

    if not changed:
        raise SystemExit("The account could not be updated.")
    print(action)


if __name__ == "__main__":
    main()
