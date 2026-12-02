"""Data Service: persistence of users and trip plans (SQLite).

Exposes resources, not SQL: /users and /trips are plain REST collections.
Trip plans are stored as JSON documents plus a few indexed columns used for
queries (owner, city, start_date).
"""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field

DB_PATH = os.getenv("DB_PATH", "trips.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    username      TEXT PRIMARY KEY,
    password_hash TEXT NOT NULL,
    created_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL REFERENCES users(username),
    city       TEXT NOT NULL,
    start_date TEXT NOT NULL,
    days       INTEGER NOT NULL,
    document   TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trips_owner ON trips(owner);
"""


@contextmanager
def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    os.makedirs(os.path.dirname(os.path.abspath(DB_PATH)), exist_ok=True)
    with db() as c:
        c.executescript(SCHEMA)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


app = FastAPI(
    title="data-store",
    version="1.0.0",
    description="Data layer. CRUD access to users and trip plans. Internal service: "
                "it stores credentials hashes but never computes them (see logic-auth).",
)


@app.on_event("startup")
def _startup() -> None:
    init_db()


# ---------------------------------------------------------------- models
class UserIn(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$")
    password_hash: str = Field(..., min_length=10)


class UserOut(BaseModel):
    username: str
    created_at: str


class UserCredentials(UserOut):
    password_hash: str


class TripIn(BaseModel):
    owner: str
    city: str
    start_date: date
    days: int = Field(..., ge=1, le=16)
    document: dict[str, Any] = Field(..., description="Full plan document (free-form JSON)")


class TripOut(TripIn):
    id: int
    href: str
    created_at: str
    updated_at: str


class TripSummary(BaseModel):
    id: int
    href: str
    owner: str
    city: str
    start_date: date
    days: int
    updated_at: str


def _trip(row: sqlite3.Row) -> TripOut:
    return TripOut(id=row["id"], href=f"/trips/{row['id']}", owner=row["owner"], city=row["city"],
                   start_date=row["start_date"], days=row["days"],
                   document=json.loads(row["document"]),
                   created_at=row["created_at"], updated_at=row["updated_at"])


def _etag(row: sqlite3.Row) -> str:
    return '"' + hashlib.sha1(f"{row['id']}:{row['updated_at']}:{row['document']}".encode()).hexdigest() + '"'


# ---------------------------------------------------------------- endpoints
@app.get("/health", tags=["ops"])
def health():
    with db() as c:
        c.execute("SELECT 1")
    return {"status": "ok", "service": "data-store"}


@app.post("/users", status_code=status.HTTP_201_CREATED, response_model=UserOut, tags=["users"])
def create_user(user: UserIn, response: Response):
    ts = now()
    try:
        with db() as c:
            c.execute("INSERT INTO users(username, password_hash, created_at) VALUES (?,?,?)",
                      (user.username, user.password_hash, ts))
    except sqlite3.IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, f"User '{user.username}' already exists")
    response.headers["Location"] = f"/users/{user.username}"
    return UserOut(username=user.username, created_at=ts)


@app.get("/users/{username}", response_model=UserCredentials, tags=["users"],
         summary="Fetch a user including the password hash (internal use by logic-auth)")
def get_user(username: str):
    with db() as c:
        row = c.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return UserCredentials(**dict(row))


@app.post("/trips", status_code=status.HTTP_201_CREATED, response_model=TripOut, tags=["trips"])
def create_trip(trip: TripIn, response: Response):
    ts = now()
    try:
        with db() as c:
            cur = c.execute(
                "INSERT INTO trips(owner, city, start_date, days, document, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?)",
                (trip.owner, trip.city, trip.start_date.isoformat(), trip.days,
                 json.dumps(trip.document), ts, ts))
            row = c.execute("SELECT * FROM trips WHERE id = ?", (cur.lastrowid,)).fetchone()
    except sqlite3.IntegrityError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Unknown owner '{trip.owner}'")
    response.headers["Location"] = f"/trips/{row['id']}"
    response.headers["ETag"] = _etag(row)
    return _trip(row)


@app.get("/trips", response_model=list[TripSummary], tags=["trips"])
def list_trips(owner: str | None = Query(None), city: str | None = Query(None),
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    sql, args = "SELECT * FROM trips WHERE 1=1", []
    if owner:
        sql += " AND owner = ?"
        args.append(owner)
    if city:
        sql += " AND lower(city) = lower(?)"
        args.append(city)
    sql += " ORDER BY id DESC LIMIT ? OFFSET ?"
    args += [limit, offset]
    with db() as c:
        rows = c.execute(sql, args).fetchall()
    return [TripSummary(id=r["id"], href=f"/trips/{r['id']}", owner=r["owner"], city=r["city"],
                        start_date=r["start_date"], days=r["days"], updated_at=r["updated_at"])
            for r in rows]


@app.head("/trips/{trip_id}", tags=["trips"], summary="Trip metadata only (ETag, Last-Modified)")
def head_trip(trip_id: int, request: Request, response: Response):
    get_trip(trip_id, request, response)
    return Response(status_code=status.HTTP_200_OK, headers=dict(response.headers))


@app.get("/trips/{trip_id}", response_model=TripOut, tags=["trips"],
         summary="Get a trip. Supports conditional GET via If-None-Match.")
def get_trip(trip_id: int, request: Request, response: Response):
    with db() as c:
        row = c.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
    etag = _etag(row)
    if request.headers.get("If-None-Match") == etag:
        return Response(status_code=status.HTTP_304_NOT_MODIFIED, headers={"ETag": etag})
    response.headers["ETag"] = etag
    response.headers["Last-Modified"] = row["updated_at"]
    return _trip(row)


@app.put("/trips/{trip_id}", response_model=TripOut, tags=["trips"],
         summary="Replace a trip (idempotent). Supports optimistic locking via If-Match.")
def replace_trip(trip_id: int, trip: TripIn, request: Request, response: Response):
    with db() as c:
        row = c.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
        if_match = request.headers.get("If-Match")
        if if_match and if_match != _etag(row):
            raise HTTPException(status.HTTP_412_PRECONDITION_FAILED, "Trip was modified concurrently")
        c.execute("UPDATE trips SET owner=?, city=?, start_date=?, days=?, document=?, updated_at=? "
                  "WHERE id=?",
                  (trip.owner, trip.city, trip.start_date.isoformat(), trip.days,
                   json.dumps(trip.document), now(), trip_id))
        row = c.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
    response.headers["ETag"] = _etag(row)
    return _trip(row)


@app.delete("/trips/{trip_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["trips"])
def delete_trip(trip_id: int):
    with db() as c:
        cur = c.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
    if cur.rowcount == 0:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trip not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
