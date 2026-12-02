#!/usr/bin/env python3
"""tripcli - command-line client for the Smart Trip Planner.

Talks only to the public Process-Centric API (default http://localhost:8000).
Uses the Python standard library only, so no installation is needed.

  python cli/tripcli.py register alice
  python cli/tripcli.py login alice
  python cli/tripcli.py plan Trento --days 3 --interests culture nature
  python cli/tripcli.py list
  python cli/tripcli.py show 1
  python cli/tripcli.py refresh 1
  python cli/tripcli.py delete 1
"""
import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = os.getenv("TRIP_API", "http://localhost:8000").rstrip("/")
TOKEN_FILE = Path.home() / ".tripcli_token"
ICON = {"great": "[sun]  ", "fair": "[cloud]", "poor": "[rain] ", "unknown": "[?]    "}

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def request(method: str, path: str, body=None, auth=True):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if auth:
        if not TOKEN_FILE.exists():
            sys.exit("Not logged in. Run: tripcli login <username>")
        headers["Authorization"] = f"Bearer {TOKEN_FILE.read_text().strip()}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read()).get("detail")
        except ValueError:
            detail = e.reason
        sys.exit(f"Error {e.code}: {detail}")
    except urllib.error.URLError as e:
        sys.exit(f"Cannot reach {API}: {e.reason}. Is `docker compose up` running?")


def ask_password(args) -> str:
    return args.password or getpass.getpass("Password: ")


def print_plan(p: dict, trace: bool = True) -> None:
    city = p["city"]
    print(f"\nPlan #{p['id']}  {city['name']}  ({city.get('display_name', '')})")
    print(f"Owner: {p['owner']}   Start: {p['start_date']}   Sources: "
          + ", ".join(f"{k}={v}" for k, v in p["sources"].items()))
    for w in p["warnings"]:
        print(f"  ! {w}")
    for d in p["days"]:
        print(f"\n{d['date']}  {ICON.get(d['label'], '')} {d['label'].upper():7} score {d['outdoor_score']:>3}/100"
              f"  {d.get('summary') or ''}")
        for s in d["stops"]:
            print(f"   {s['order']}. {s['poi']['name']:<42} {s['poi']['category']:<10} {s['setting']:<7}"
                  f" {s['visit_minutes']:>3} min  +{s['leg_km']:.1f} km walk")
        print(f"   -> {d['walking_km']:.1f} km walking, ~{d['total_minutes'] // 60}h{d['total_minutes'] % 60:02d}")
        for n in d.get("notes", []):
            print(f"   * {n}")
    orch = p.get("orchestration")
    if trace and orch:
        print(f"\nOrchestration ({orch['total_ms']} ms):")
        for s in orch["steps"]:
            print(f"   {s['step']:<34} {s['service']:<16} {s['call']:<24} {s['status']}  {s['ms']:>5} ms")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="tripcli", description="Smart Trip Planner CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("register", "login"):
        s = sub.add_parser(name)
        s.add_argument("username")
        s.add_argument("--password", help="omit to be prompted")
    pl = sub.add_parser("plan", help="plan a new trip (scenario 1)")
    pl.add_argument("city")
    pl.add_argument("--start", help="YYYY-MM-DD (default today)")
    pl.add_argument("--days", type=int, default=3)
    pl.add_argument("--interests", nargs="*", default=[],
                    choices=["culture", "history", "nature", "family", "sightseeing"])
    pl.add_argument("--stops", type=int, default=4, help="max stops per day")
    pl.add_argument("--radius", type=int, default=2500, help="search radius in metres")
    sub.add_parser("list", help="list my plans")
    for name in ("show", "refresh", "delete"):
        s = sub.add_parser(name)
        s.add_argument("id", type=int)
    sub.add_parser("health", help="status of all services")
    a = ap.parse_args(argv)

    if a.cmd == "register":
        _, body = request("POST", "/auth/register", {"username": a.username, "password": ask_password(a)}, auth=False)
        print(f"Registered '{body['username']}'. Now run: tripcli login {body['username']}")
    elif a.cmd == "login":
        _, body = request("POST", "/auth/login", {"username": a.username, "password": ask_password(a)}, auth=False)
        TOKEN_FILE.write_text(body["access_token"])
        print(f"Logged in. Token valid for {body['expires_in'] // 60} minutes.")
    elif a.cmd == "plan":
        payload = {"city": a.city, "days": a.days, "interests": a.interests,
                   "max_stops_per_day": a.stops, "radius_m": a.radius}
        if a.start:
            payload["start_date"] = a.start
        print(f"Planning {a.days} day(s) in {a.city}...")
        _, body = request("POST", "/plans", payload)
        print_plan(body)
    elif a.cmd == "list":
        _, body = request("GET", "/plans")
        if not body:
            print("No plans yet.")
        for p in body:
            print(f"#{p['id']:<4} {p['city']:<20} {p['start_date']}  {p['days']} day(s)  updated {p['updated_at']}")
    elif a.cmd == "show":
        _, body = request("GET", f"/plans/{a.id}")
        print_plan(body, trace=False)
    elif a.cmd == "refresh":
        _, body = request("POST", f"/plans/{a.id}/refresh")
        if not body["changed"]:
            print("Forecast unchanged: plan is still optimal.")
        for c in body["changes"]:
            print(f"{c['date']}: {c['old_label']} ({c['old_score']}) -> {c['new_label']} ({c['new_score']})"
                  f"  added {c['added'] or '-'}  removed {c['removed'] or '-'}")
        print_plan(body["plan"])
    elif a.cmd == "delete":
        request("DELETE", f"/plans/{a.id}")
        print(f"Plan #{a.id} deleted.")
    elif a.cmd == "health":
        _, body = request("GET", "/health", auth=False)
        print(json.dumps(body, indent=2))


if __name__ == "__main__":
    main()
