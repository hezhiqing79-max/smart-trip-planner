"""Business Logic Service: authentication.

Owns the security rules (password hashing, token issuing/validation) but not
the user records, which live in the data-store service. Tokens are stateless
JWTs (HS256); other services validate them through POST /introspect
(RFC 7662 style) so the signing secret stays inside this service.
"""
import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field

DATA_URL = os.getenv("DATA_URL", "http://data-store:8000")
JWT_SECRET = os.getenv("JWT_SECRET", "dev-only-change-me")
JWT_TTL_MIN = int(os.getenv("JWT_TTL_MIN", "60"))
ISSUER = "smart-trip-planner/logic-auth"
PBKDF2_ITERS = 200_000

app = FastAPI(
    title="logic-auth",
    version="1.0.0",
    description="Business Logic layer. Registration, login (JWT issuing) and token introspection.",
)


# ---------------------------------------------------------------- password hashing
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERS)
    return "pbkdf2_sha256${}${}${}".format(
        PBKDF2_ITERS, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, encoded: str) -> bool:
    try:
        _, iters, salt_b64, dk_b64 = encoded.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt_b64), int(iters))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- models
class Credentials(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=6, max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class IntrospectIn(BaseModel):
    token: str


class IntrospectOut(BaseModel):
    active: bool
    sub: str | None = None
    exp: int | None = None


def data_client() -> httpx.Client:
    return httpx.Client(base_url=DATA_URL, timeout=5.0)


# ---------------------------------------------------------------- endpoints
@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "service": "logic-auth"}


@app.post("/users", status_code=status.HTTP_201_CREATED, tags=["auth"], summary="Register a new user")
def register(cred: Credentials, response: Response):
    try:
        with data_client() as c:
            r = c.post("/users", json={"username": cred.username,
                                        "password_hash": hash_password(cred.password)})
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "data-store unavailable")
    if r.status_code == 409:
        raise HTTPException(status.HTTP_409_CONFLICT, "Username already taken")
    if r.status_code != 201:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, "Unexpected data-store response")
    response.headers["Location"] = f"/users/{cred.username}"
    return {"username": cred.username, "created_at": r.json()["created_at"]}


@app.post("/tokens", response_model=TokenOut, tags=["auth"], summary="Log in and obtain a JWT")
def login(cred: Credentials):
    try:
        with data_client() as c:
            r = c.get(f"/users/{cred.username}")
    except httpx.HTTPError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "data-store unavailable")
    if r.status_code != 200 or not verify_password(cred.password, r.json()["password_hash"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password",
                            headers={"WWW-Authenticate": "Bearer"})
    now = datetime.now(timezone.utc)
    claims = {"sub": cred.username, "iss": ISSUER, "iat": now,
              "exp": now + timedelta(minutes=JWT_TTL_MIN)}
    token = jwt.encode(claims, JWT_SECRET, algorithm="HS256")
    return TokenOut(access_token=token, expires_in=JWT_TTL_MIN * 60)


@app.post("/introspect", response_model=IntrospectOut, tags=["auth"],
          summary="Validate a token (RFC 7662 style). Always 200; check `active`.")
def introspect(body: IntrospectIn):
    try:
        claims = jwt.decode(body.token, JWT_SECRET, algorithms=["HS256"], issuer=ISSUER)
    except jwt.PyJWTError:
        return IntrospectOut(active=False)
    return IntrospectOut(active=True, sub=claims["sub"], exp=claims["exp"])
