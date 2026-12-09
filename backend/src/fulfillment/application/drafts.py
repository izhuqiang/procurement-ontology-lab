import json
from urllib.parse import urlencode
from uuid import uuid4
from ..db import Error, canonical, digest, one
from .queries import check_day, context, explain
from .versions import schema


def audit(c, who, request_id, action, details):
    c.execute(
        "INSERT INTO audit(request_id,subject,action,details) VALUES(?,?,?,?)",
        (request_id, who.subject, action, canonical(details)),
    )


def activate(c, who, request_id, version, expected_activation_seq):
    who.require("admin")
    env = context(c)
    if env["activation_seq"] != expected_activation_seq:
        raise Error(409, "VERSION_CHANGED", "规则版本已切换", current=env)
    schema(c, version)
    if version != env["version"]:
        c.execute(
            "UPDATE environment SET version=?,activation_seq=activation_seq+1 WHERE id=1",
            (version,),
        )
        audit(c, who, request_id, "activate", context(c))
    return context(c)


def switch(c, who, request_id, dataset_id, business_date, expected_context_rev):
    who.require("admin")
    env = context(c)
    if env["context_rev"] != expected_context_rev:
        raise Error(409, "CONTEXT_CHANGED", "业务上下文已切换", current=env)
    check_day(c, dataset_id, business_date)
    if (dataset_id, business_date) != (env["dataset_id"], env["business_date"]):
        c.execute(
            "UPDATE environment SET dataset_id=?,business_date=?,context_rev=context_rev+1 WHERE id=1",
            (dataset_id, business_date),
        )
        audit(c, who, request_id, "switch_context", context(c))
    return context(c)


def check_context(env, dataset_id, as_of, version, activation_seq, context_rev):
    if (dataset_id, as_of, context_rev) != (
        env["dataset_id"],
        env["business_date"],
        env["context_rev"],
    ):
        raise Error(409, "CONTEXT_CHANGED", "业务上下文已切换", current=env)
    if (version, activation_seq) != (env["version"], env["activation_seq"]):
        raise Error(409, "VERSION_CHANGED", "规则版本已切换", current=env)


def eligible(c, who, dataset_id, as_of, version, order_no, line_no):
    evidence = explain(c, who, dataset_id, as_of, version, order_no, line_no)
    if not evidence["eligible"]:
        raise Error(
            409, "NOT_ELIGIBLE", "此订单行当前不符合催交条件", evidence=evidence
        )
    return evidence


def preview(c, who, dataset_id, as_of, version, order_no, line_no):
    who.require("buyer", human=False)
    env = context(c)
    # Resolve ownership even when a stale deep link points at an older context.
    explain(c, who, dataset_id, as_of, version, order_no, line_no)
    check_context(
        env, dataset_id, as_of, version, env["activation_seq"], env["context_rev"]
    )
    ev = eligible(c, who, dataset_id, as_of, version, order_no, line_no)
    target = dict(
        dataset_id=dataset_id,
        as_of=as_of,
        version=version,
        order_no=order_no,
        line_no=line_no,
        activation_seq=env["activation_seq"],
        context_rev=env["context_rev"],
    )
    body = f"请确认 {order_no} 第 {line_no} 行剩余 {ev['outstanding_qty']} {ev['unit']}的预计交付日期。"
    return {
        **target,
        "evidence": ev,
        "body": body,
        "confirm_url": "/followups/prepare?" + urlencode(target),
    }


def get_draft(c, who, id):
    row = one(c, "SELECT * FROM draft WHERE id=?", (id,))
    ev = json.loads(row["evidence"])
    explain(
        c,
        who,
        row["dataset_id"],
        row["business_date"],
        ev["version"],
        row["order_no"],
        row["line_no"],
    )
    return {k: row[k] for k in ("id", "body", "created_at", "created_by")} | {
        "evidence": ev
    }


def save(
    c,
    who,
    request_id,
    key,
    dataset_id,
    as_of,
    expected_version,
    order_no,
    line_no,
    expected_activation_seq,
    expected_context_rev,
    body,
):
    who.require("buyer")
    body = body.strip()
    if not 1 <= len(body) <= 2000 or not key or len(key) > 200:
        raise Error(422, "INVALID_INPUT", "请检查草稿正文或幂等键")
    one(
        c,
        """SELECT l.line_no FROM order_lines l JOIN purchase_orders p USING(dataset_id,order_no)
        WHERE dataset_id=? AND order_no=? AND line_no=? AND p.buyer_id=?""",
        (dataset_id, order_no, line_no, who.subject),
    )
    checksum = digest(
        [
            dataset_id,
            as_of,
            expected_version,
            expected_activation_seq,
            expected_context_rev,
            order_no,
            line_no,
            body,
        ]
    )
    old = c.execute(
        "SELECT id,request_digest FROM draft WHERE created_by=? AND idempotency_key=?",
        (who.subject, key),
    ).fetchone()
    if old:
        if old["request_digest"] != checksum:
            raise Error(409, "IDEMPOTENCY_CONFLICT", "此确认键已用于另一份请求")
        return get_draft(c, who, old["id"]), 200
    env = context(c)
    check_context(
        env,
        dataset_id,
        as_of,
        expected_version,
        expected_activation_seq,
        expected_context_rev,
    )
    ev = eligible(c, who, dataset_id, as_of, expected_version, order_no, line_no)
    old = c.execute(
        "SELECT id FROM draft WHERE dataset_id=? AND order_no=? AND line_no=? AND business_date=?",
        (dataset_id, order_no, line_no, as_of),
    ).fetchone()
    if old:
        raise Error(409, "DRAFT_EXISTS", "此行当天已有草稿", draft_id=old["id"])
    id = str(uuid4())
    ev.update(activation_seq=expected_activation_seq, context_rev=expected_context_rev)
    c.execute(
        """INSERT INTO draft(id,dataset_id,order_no,line_no,business_date,created_by,idempotency_key,request_digest,
        body,evidence) VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (
            id,
            dataset_id,
            order_no,
            line_no,
            as_of,
            who.subject,
            key,
            checksum,
            body,
            canonical(ev),
        ),
    )
    audit(c, who, request_id, "create_draft", {"draft_id": id, **env})
    return get_draft(c, who, id), 201
