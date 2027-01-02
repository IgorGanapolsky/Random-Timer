#!/usr/bin/env python3
"""Set App Store Connect releaseType for a version (default: MANUAL)."""

from __future__ import annotations

import argparse
import json

from scripts.asc.asc_client import ASCClient, AscClientError
from scripts.asc.asc_poll_version_state import find_app_store_version_id
from scripts.asc.asc_release_type import DEFAULT_RELEASE_TYPE, apply_release_type
from scripts.asc.asc_submit_for_review import die, get_app


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-id", default="com.igorganapolsky.randomtimer")
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--release-type",
        default=DEFAULT_RELEASE_TYPE,
        choices=("MANUAL", "AFTER_APPROVAL"),
        help="MANUAL holds an approved version; AFTER_APPROVAL lets it go live by itself.",
    )
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        client = ASCClient.from_env(timeout=30)
    except AscClientError as exc:
        die(str(exc), code=2)

    app = get_app(client, args.bundle_id)
    app_id = app["id"]
    version_id, state = find_app_store_version_id(
        client, app_id=app_id, version=args.version
    )

    try:
        result = apply_release_type(
            client, version_id=version_id, release_type=args.release_type
        )
    except AscClientError as exc:
        die(str(exc))
    payload = {
        "app_id": app_id,
        "version": args.version,
        "state": state,
        **result,
    }
    if args.json:
        print(json.dumps(payload))
    else:
        print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
