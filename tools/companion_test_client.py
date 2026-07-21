"""Minimal standard-library client for the local Gwendolyn companion API."""
from __future__ import annotations
import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BASE = "http://127.0.0.1:8766"

def call(method: str, path: str, payload: dict | None = None) -> dict:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = Request(BASE + path, data=body, method=method, headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=3) as response:
            return json.load(response)
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"API rejected request ({exc.code}): {detail}") from exc
    except URLError as exc:
        raise SystemExit(f"Vector companion API unavailable: {exc.reason}") from exc

def main() -> None:
    parser = argparse.ArgumentParser(description="Manual client for ReStim Vector's bounded companion API")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("state")
    volume = sub.add_parser("volume")
    volume.add_argument("target", type=float)
    volume.add_argument("seconds", type=float)
    sub.add_parser("neutral")
    args = parser.parse_args()
    if args.command == "state": result = call("GET", "/api/companion/state")
    elif args.command == "volume": result = call("POST", "/api/companion/volume-target", {"target_percent": args.target, "transition_seconds": args.seconds})
    else: result = call("POST", "/api/companion/hard-neutral", {})
    print(json.dumps(result, indent=2))

if __name__ == "__main__":
    main()
