"""Manage who may sign in: ``python -m midas_web.users add|remove|list``.

Reads MIDAS_WEB_DATABASE_URL. Changes apply to the person's next request. Whoever can run this
already controls the database.
"""

import argparse
import os
import sys
from collections.abc import Mapping, Sequence

from midas_web.store import ReportStore, StoreError, normalise_email


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m midas_web.users", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show who may sign in")
    for name, text in (("add", "let a person sign in"), ("remove", "end a person's access")):
        commands.add_parser(name, help=text).add_argument("email")
    args = parser.parse_args(argv)

    url = env.get("MIDAS_WEB_DATABASE_URL", "").strip()
    if not url:
        print("MIDAS_WEB_DATABASE_URL is not set", file=sys.stderr)
        return 2
    store = ReportStore(url)
    try:
        if args.command == "list":
            for email in store.allowed():
                print(email)
            return 0
        email = normalise_email(args.email)
        name, at, domain = email.partition("@")
        if not (name and at and domain) or any(c.isspace() or c in ",\x00" for c in email):
            print("that is not an email address", file=sys.stderr)
            return 2
        if args.command == "add":
            print("added" if store.allow(email) else "already allowed")
            return 0
        if store.disallow(email):
            print("removed")
            return 0
        print("not on the list", file=sys.stderr)
        return 1
    except StoreError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
