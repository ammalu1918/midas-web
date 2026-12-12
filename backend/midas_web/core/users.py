"""Manage who may sign in: ``python -m midas_web.core.users list|add|remove|grant-admin|revoke-admin``.

Reads MIDAS_WEB_DATABASE_URL. Changes apply to the person's next request. Whoever can run this
already controls the database. Every change is recorded in the Access audit with the actor "cli".
"""

import argparse
import os
import sys
from collections.abc import Mapping, Sequence

from midas_web.core.store import AccessError, ReportStore, StoreError

ACTOR = "cli"


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="python -m midas_web.core.users", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="show who may sign in; administrators are marked")
    add = commands.add_parser("add", help="let a person sign in")
    add.add_argument("--admin", action="store_true", help="make them an administrator too")
    add.add_argument("email")
    for name, text in (
        ("remove", "end a person's access"),
        ("grant-admin", "make a listed person an administrator"),
        ("revoke-admin", "take the administrator role from a listed person"),
    ):
        commands.add_parser(name, help=text).add_argument("email")
    args = parser.parse_args(argv)

    url = env.get("MIDAS_WEB_DATABASE_URL", "").strip()
    if not url:
        print("MIDAS_WEB_DATABASE_URL is not set", file=sys.stderr)
        return 2
    store = ReportStore(url)
    try:
        if args.command == "list":
            for user in store.users():
                print(f"{user.email} (admin)" if user.is_admin else user.email)
        elif args.command == "add":
            store.add_user(args.email, is_admin=args.admin, actor=ACTOR)
            print("added")
        elif args.command == "remove":
            store.remove_user(args.email, actor=ACTOR)
            print("removed")
        else:
            grant = args.command == "grant-admin"
            _, changed = store.set_admin(args.email, grant, actor=ACTOR)
            print(("granted" if grant else "revoked") if changed else "unchanged")
        return 0
    except AccessError as exc:
        print(f"{exc.message} ({exc.code})", file=sys.stderr)
        return 2 if exc.code == "INVALID_EMAIL" else 1
    except StoreError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
