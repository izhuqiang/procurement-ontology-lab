import secrets
import time
from dataclasses import dataclass
from ..db import Error, digest

ROLES = {
    "buyer-01": "buyer",
    "buyer-02": "buyer",
    "reviewer-01": "reviewer",
    "admin-01": "admin",
}


@dataclass(frozen=True)
class Principal:
    subject: str
    agent: bool = False

    @property
    def role(self):
        return ROLES[self.subject]

    def require(self, role, human=True):
        if self.role != role or (human and self.agent):
            raise Error(403, "FORBIDDEN", "当前身份无此操作权限")


def issue(c, subject, purpose):
    if subject not in ROLES or (purpose == "agent" and ROLES[subject] != "buyer"):
        raise Error(422, "INVALID_SUBJECT", "账号不支持此凭据")
    token = secrets.token_urlsafe(24)
    c.execute(
        "INSERT INTO credential VALUES(?,?,?,?,NULL)",
        (
            digest(token),
            purpose,
            subject,
            int(time.time()) + (300 if purpose == "login" else 3600),
        ),
    )
    return token


def credential(c, token, purpose):
    row = c.execute(
        "SELECT subject FROM credential WHERE hash=? AND purpose=? AND expires_at>? AND consumed_at IS NULL",
        (digest(token), purpose, time.time()),
    ).fetchone()
    if not row:
        raise Error(401, "UNAUTHORIZED", "凭据无效或已过期")
    return Principal(row[0], purpose == "agent")


def login(c, code):
    who = credential(c, code, "login")
    token = secrets.token_urlsafe(32)
    csrf = digest(["csrf", token])
    c.execute(
        "UPDATE credential SET consumed_at=? WHERE hash=?",
        (int(time.time()), digest(code)),
    )
    c.execute(
        "INSERT INTO web_session VALUES(?,?,?,?)",
        (digest(token), who.subject, digest(csrf), int(time.time()) + 8 * 3600),
    )
    return who, token, csrf


def session(c, cookie, csrf=None):
    row = c.execute(
        "SELECT subject,csrf_hash FROM web_session WHERE hash=? AND expires_at>?",
        (digest(cookie), time.time()),
    ).fetchone()
    if not row:
        raise Error(401, "UNAUTHORIZED", "请使用一次性登录码登录")
    if csrf is not None and not secrets.compare_digest(row[1], digest(csrf)):
        raise Error(403, "CSRF_INVALID", "请重新登录以刷新操作凭据")
    return Principal(row[0])
