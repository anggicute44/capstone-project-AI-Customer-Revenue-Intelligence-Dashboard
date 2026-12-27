"""Password verification, short-lived JWTs, and role authorization."""

from datetime import datetime, timedelta, timezone
from dataclasses import replace
import secrets
from typing import Any, Callable

from argon2 import PasswordHasher, exceptions as argon2_exceptions
import jwt
from fastapi import Cookie, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from auth_store import (
    ROLES,
    AuthUser,
    create_demo_session,
    get_demo_user_by_id,
    get_user_by_email,
    get_user_by_id,
)
from config import (
    AUTH_COOKIE_NAME,
    AUTH_TOKEN_AUDIENCE,
    AUTH_TOKEN_ISSUER,
    AUTH_TOKEN_TTL_SECONDS,
    CORS_ORIGINS,
    DEMO_LOGIN_ENABLED,
    PUBLIC_DEMO,
    SHARED_ACCOUNT_FILE,
    get_auth_secret,
)
from functools import lru_cache
import json
from urllib.parse import urlsplit
import uuid

DEMO_DASHBOARD_ROLES = frozenset({"marketing", "crm", "sales", "product", "admin"})
_password_hasher = PasswordHasher()
_dummy_password_hash = _password_hasher.hash(secrets.token_urlsafe(32))
_bearer_scheme = HTTPBearer(auto_error=False)


SHARED_PREFIX = "shared:"


@lru_cache(maxsize=1)
def shared_account() -> dict[str, str] | None:
    """The team's shared login, if BACKEND/shared_account.json exists."""
    try:
        data = json.loads(SHARED_ACCOUNT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data.get("email"), str) or not isinstance(data.get("password_hash"), str):
        return None
    # akun tim (presentasi): boleh pindah ke semua dashboard
    return {"email": data["email"].strip().casefold(), "password_hash": data["password_hash"],
            "default_role": data.get("default_role", "crm"), "roles": tuple(sorted(DEMO_DASHBOARD_ROLES))}


DEMO_ACCOUNTS_FILE = SHARED_ACCOUNT_FILE.with_name("demo_accounts.json")


@lru_cache(maxsize=1)
def shared_accounts() -> dict[str, dict[str, str]]:
    """All shared logins by email: the team account plus the per-department demo accounts
    (BACKEND/demo_accounts.json, argon2 hashes only), the same ones the team's Vercel site used."""
    accounts: dict[str, dict[str, str]] = {}
    main = shared_account()
    if main is not None:
        accounts[main["email"]] = main
    try:
        extra = json.loads(DEMO_ACCOUNTS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        extra = []
    for item in extra if isinstance(extra, list) else []:
        if isinstance(item, dict) and isinstance(item.get("email"), str) and isinstance(item.get("password_hash"), str):
            email = item["email"].strip().casefold()
            role = item.get("default_role", "crm")
            # akun per departemen: terkunci di dashboard departemennya sendiri
            accounts.setdefault(email, {"email": email, "password_hash": item["password_hash"],
                                        "default_role": role, "roles": (role,)})
    return accounts


def is_shared_user(user: AuthUser) -> bool:
    return user.user_id.startswith(SHARED_PREFIX)


def authenticate_shared(email: str, password: str, requested_role: str | None) -> AuthUser | None:
    """Return a stateless user for the shared account, None if the email is not it."""
    account = shared_accounts().get(email.strip().casefold())
    if account is None:
        return None
    try:
        _password_hasher.verify(account["password_hash"], password)
    except argon2_exceptions.VerificationError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Email atau password salah.") from None
    role = requested_role or account["default_role"]
    return AuthUser(user_id=f"{SHARED_PREFIX}{uuid.uuid4()}", email=account["email"], role=role,
                    password_hash="", is_active=True, token_version=0, is_demo=False,
                    roles=tuple(account["roles"]))


def require_trusted_origin(request: Request) -> None:
    origin = request.headers.get("origin", "").rstrip("/")
    if PUBLIC_DEMO and origin and urlsplit(origin).netloc == request.headers.get("host", ""):
        return  # same-origin request from the bundled frontend
    if not origin or origin not in CORS_ORIGINS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This request origin is not allowed.",
        )


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def authenticate(email: str, password: str) -> AuthUser:
    user = get_user_by_email(email)
    password_hash = user.password_hash if user else _dummy_password_hash
    try:
        password_matches = _password_hasher.verify(password_hash, password)
    except (
        argon2_exceptions.InvalidHashError,
        argon2_exceptions.VerifyMismatchError,
        argon2_exceptions.VerificationError,
    ):
        password_matches = False

    if user is None or not user.is_active or not password_matches:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def create_access_token(
    user: AuthUser,
    *,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    now = datetime.now(timezone.utc)
    expires_at = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(seconds=AUTH_TOKEN_TTL_SECONDS)
    )
    claims = {
        "sub": user.user_id,
        "jti": secrets.token_urlsafe(16),
        "iat": now,
        "exp": expires_at,
        "iss": AUTH_TOKEN_ISSUER,
        "aud": AUTH_TOKEN_AUDIENCE,
        "ver": user.token_version,
        "demo": user.is_demo,
        "role": user.role,
    }
    if user.is_demo and PUBLIC_DEMO:
        claims["email"] = user.email
    if is_shared_user(user):
        claims["email"] = user.email
        claims["shared"] = True
    token = jwt.encode(claims, get_auth_secret(), algorithm="HS256")
    return token, expires_at


def create_demo_access_token(email: str, role: str) -> tuple[AuthUser, str, datetime]:
    if not DEMO_LOGIN_ENABLED:
        raise RuntimeError("Demo login is disabled.")
    if role not in ROLES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The selected department is invalid.",
        )
    expires_delta = timedelta(seconds=AUTH_TOKEN_TTL_SECONDS)
    expires_at = datetime.now(timezone.utc) + expires_delta
    if PUBLIC_DEMO:
        user = AuthUser(user_id=f"demo-{uuid.uuid4()}", email=email, role=role, password_hash="",
                        is_active=True, token_version=0, is_demo=True)
    else:
        user = create_demo_session(email, role, expires_at)
    token, token_expires_at = create_access_token(user, expires_delta=expires_delta)
    return user, token, token_expires_at


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication is required or the session is no longer valid.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    token_cookie: str | None = Cookie(default=None, alias=AUTH_COOKIE_NAME),
) -> AuthUser:
    if credentials is not None and credentials.scheme.casefold() != "bearer":
        raise _unauthorized()
    if (
        credentials is not None
        and token_cookie is not None
        and credentials.credentials != token_cookie
    ):
        raise _unauthorized()
    token = credentials.credentials if credentials is not None else token_cookie
    if token is None:
        raise _unauthorized()

    try:
        claims: dict[str, Any] = jwt.decode(
            token,
            get_auth_secret(),
            algorithms=["HS256"],
            issuer=AUTH_TOKEN_ISSUER,
            audience=AUTH_TOKEN_AUDIENCE,
            options={
                "require": ["aud", "exp", "iat", "iss", "jti", "sub", "ver"]
            },
        )
    except jwt.InvalidTokenError:
        raise _unauthorized() from None

    user_id = claims.get("sub")
    token_version = claims.get("ver")
    is_demo = claims.get("demo", False)
    if (
        not isinstance(user_id, str)
        or not isinstance(token_version, int)
        or not isinstance(is_demo, bool)
    ):
        raise _unauthorized()

    if claims.get("shared") is True:
        account = shared_accounts().get(str(claims.get("email", "")))
        role = claims.get("role")
        if (account is None or claims.get("email") != account["email"]
                or not user_id.startswith(SHARED_PREFIX) or role not in account["roles"]):
            raise _unauthorized()
        return AuthUser(user_id=user_id, email=account["email"], role=role, password_hash="",
                        is_active=True, token_version=token_version, is_demo=False,
                        roles=tuple(account["roles"]))
    if is_demo:
        if not DEMO_LOGIN_ENABLED:
            raise _unauthorized()
        if PUBLIC_DEMO:
            email = claims.get("email")
            role = claims.get("role")
            if not isinstance(email, str) or role not in DEMO_DASHBOARD_ROLES:
                raise _unauthorized()
            user = AuthUser(user_id=user_id, email=email, role=role, password_hash="",
                            is_active=True, token_version=token_version, is_demo=True,
                            roles=tuple(sorted(DEMO_DASHBOARD_ROLES)))
        else:
            user = get_demo_user_by_id(user_id)
    else:
        user = get_user_by_id(user_id)
    if (
        user is None
        or not user.is_active
        or user.is_demo != is_demo
        or user.token_version != token_version
    ):
        raise _unauthorized()
    active_role = claims.get("role", user.role)
    if not isinstance(active_role, str) or active_role not in user.dashboard_roles:
        raise _unauthorized()
    return replace(user, role=active_role)


def require_roles(
    *allowed_roles: str,
    allow_demo_dashboard_access: bool = False,
    demo_allowed_roles: tuple[str, ...] | None = None,
) -> Callable[..., AuthUser]:
    allowed = frozenset(allowed_roles)
    demo_allowed = (
        allowed
        if demo_allowed_roles is None
        else frozenset(demo_allowed_roles)
    )
    if not demo_allowed.issubset(allowed):
        raise ValueError("Demo roles must be included in the allowed roles.")

    def authorize(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        if user.is_demo:
            demo_dashboard_access = (
                allow_demo_dashboard_access
                and DEMO_LOGIN_ENABLED
                and demo_allowed.issubset(DEMO_DASHBOARD_ROLES)
                and user.role in demo_allowed
            )
            if not demo_dashboard_access:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="This demo session does not have permission to access this resource.",
                )
            return user

        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This account does not have permission to access this resource.",
            )
        return user

    return authorize
