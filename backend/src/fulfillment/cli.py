import argparse
from pathlib import Path
from alembic import command
from alembic.config import Config
from .db import Error, root, transaction
from .application.access import ROLES, issue
from .application.datasets import init_demo, seal
from .application.queries import context


def migrate():
    command.upgrade(Config(str(root() / "backend/alembic.ini")), "head")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("migrate", "init-demo", "status"):
        sub.add_parser(name)
    sub.add_parser("import-dataset").add_argument("folder", type=Path)
    for name in ("login-code", "agent-token"):
        sub.add_parser(name).add_argument("--subject", choices=ROLES, required=True)
    args = p.parse_args()
    if args.cmd == "migrate":
        migrate()
        return
    try:
        with transaction(write=args.cmd != "status") as c:
            if args.cmd == "init-demo":
                init_demo(c)
                print(context(c))
            elif args.cmd == "import-dataset":
                print(seal(c, args.folder))
            elif args.cmd == "status":
                print(context(c))
                for table in ("dataset", "version"):
                    for row in c.execute(f"SELECT * FROM {table}"):
                        print(row[0], row["digest"])
            else:
                print(
                    issue(
                        c,
                        args.subject,
                        "login" if args.cmd == "login-code" else "agent",
                    )
                )
    except Error as exc:
        p.exit(1, f"{exc.payload}\n")
