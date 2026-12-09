import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path


def root():
    return Path(
        os.environ.get("FULFILLMENT_ROOT", Path(__file__).resolve().parents[3])
    ).resolve()


def db_path():
    return root() / os.environ.get("FULFILLMENT_DB_PATH", "var/fulfillment.sqlite3")


class Error(Exception):
    def __init__(self, status, code, message, **details):
        super().__init__(message)
        self.status = status
        self.payload = {"code": code, "message": message, **details}


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


@contextmanager
def transaction(write=False):
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=2, isolation_level=None)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield conn
        conn.commit()
    except sqlite3.OperationalError as exc:
        if "locked" in str(exc):
            raise Error(503, "DATABASE_BUSY", "数据库繁忙，请重试") from exc
        raise
    finally:
        conn.close()


def one(c, sql, args=()):
    row = c.execute(sql, args).fetchone()
    if row is None:
        raise Error(404, "NOT_FOUND", "记录不存在或不可见")
    return dict(row)
