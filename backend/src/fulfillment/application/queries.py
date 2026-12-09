from collections import Counter, defaultdict
from datetime import date
from ..db import Error, one
from .versions import REGISTRY, schema


def context(c):
    env = one(
        c,
        """SELECT e.dataset_id,business_date,version,activation_seq,context_rev,min_as_of,max_as_of
        FROM environment e JOIN dataset USING(dataset_id) WHERE id=1""",
    )
    return {
        **env,
        "versions": [
            r[0] for r in c.execute("SELECT version FROM version ORDER BY version")
        ],
    }


def check_day(c, dataset_id, as_of):
    meta = one(
        c,
        "SELECT * FROM dataset WHERE dataset_id=? AND sealed_at IS NOT NULL",
        (dataset_id,),
    )
    try:
        valid = (
            date.fromisoformat(as_of).isoformat() == as_of
            and meta["min_as_of"] <= as_of <= meta["max_as_of"]
        )
    except ValueError:
        valid = False
    if not valid:
        raise Error(422, "INVALID_DATE", "统计日超出数据集范围或格式错误")


def rows(c, who, dataset_id, as_of, order_no=None, line_no=None, supplier_code=None):
    check_day(c, dataset_id, as_of)
    sql = """SELECT l.dataset_id,l.order_no,l.line_no,l.unit,l.material_code,l.ordered_qty,l.promised_date,
        l.cancelled_on AS line_cancelled_on,p.cancelled_on AS order_cancelled_on,
        p.supplier_code,s.name AS supplier_name
        FROM order_lines l JOIN purchase_orders p USING(dataset_id,order_no)
        JOIN suppliers s USING(dataset_id,supplier_code) WHERE l.dataset_id=?"""
    args = [dataset_id]
    for col, value in (
        ("p.buyer_id", who.subject if who.role == "buyer" else None),
        ("p.order_no", order_no),
        ("l.line_no", line_no),
        ("p.supplier_code", supplier_code),
    ):
        if value is not None:
            sql += f" AND {col}=?"
            args.append(value)
    snapshot_sql = f"""WITH visible AS ({sql}), daily AS (
        SELECT r.order_no,r.line_no,r.posted_on,SUM(r.qty) AS qty
        FROM receipt_lines r JOIN visible v USING(dataset_id,order_no,line_no)
        WHERE r.posted_on<=? GROUP BY r.order_no,r.line_no,r.posted_on
    ), progress AS (
        SELECT *,SUM(qty) OVER (PARTITION BY order_no,line_no ORDER BY posted_on) AS cumulative
        FROM daily
    )
    SELECT v.*,COALESCE(MAX(p.cumulative),0) AS posted_qty,
        MAX(p.posted_on) AS last_receipt_on,
        MIN(CASE WHEN p.cumulative>=v.ordered_qty THEN p.posted_on END) AS first_fulfilled_on
    FROM visible v LEFT JOIN progress p USING(order_no,line_no)
    GROUP BY v.dataset_id,v.order_no,v.line_no ORDER BY v.promised_date,v.order_no,v.line_no"""
    return [dict(r) for r in c.execute(snapshot_sql, [*args, as_of])]


def calculate(c, items, as_of, version):
    rule = schema(c, version)
    grace = rule["concepts"]["overdue_for_followup"]["grace_calendar_days"]
    evaluator = REGISTRY[rule["evaluator_revision"]]
    result = []
    day = date.fromisoformat(as_of)
    for r in items:
        item = evaluator({**r, "version": version, "as_of": as_of}, as_of, grace)
        promised = date.fromisoformat(r["promised_date"])
        first = r["first_fulfilled_on"]
        item["delivery_delay_days"] = max(0, (date.fromisoformat(first) - promised).days) if first else None
        item["fulfilled_on_time"] = first <= r["promised_date"] if first else None
        item["followup_overdue_days"] = (day-date.fromisoformat(item["deadline"])).days if item["eligible"] else 0
        result.append(item)
    return result


def listing(
    c,
    who,
    dataset_id,
    as_of,
    version,
    page=1,
    page_size=50,
    supplier_code=None,
    order_no=None,
    line_no=None,
    overdue_order="desc",
):
    if page < 1 or not 1 <= page_size <= 100:
        raise Error(422, "INVALID_PAGE", "页码或分页大小无效")
    items = calculate(
        c,
        rows(c, who, dataset_id, as_of, order_no, line_no, supplier_code),
        as_of,
        version,
    )
    if order_no is None:
        items = [r for r in items if r["eligible"]]
        if overdue_order not in ("asc","desc"):
            raise Error(422,"INVALID_SORT","排序方向无效")
        items.sort(key=lambda r: r["followup_overdue_days"], reverse=overdue_order=="desc")
    totals, groups = Counter(), defaultdict(Counter)
    for r in items:
        totals[r["unit"]] += r["outstanding_qty"]
        groups[(r["supplier_code"], r["supplier_name"])][r["unit"]] += r[
            "outstanding_qty"
        ]
    return {
        "dataset_id": dataset_id,
        "as_of": as_of,
        "version": version,
        "page": page,
        "page_size": page_size,
        "total": len(items),
        "items": items[(page - 1) * page_size : page * page_size],
        "totals_by_unit": dict(totals),
        "supplier_groups": [
            {"supplier_code": code, "name": name, "totals_by_unit": dict(v)}
            for (code, name), v in sorted(groups.items())
        ],
    }


def explain(c, who, dataset_id, as_of, version, order_no, line_no):
    items = calculate(
        c, rows(c, who, dataset_id, as_of, order_no, line_no), as_of, version
    )
    if not items:
        raise Error(404, "NOT_FOUND", "订单行不存在或不可见")
    receipts = c.execute(
        """SELECT receipt_no,receipt_line_no AS line_no,posted_on,qty,unit FROM receipt_lines
        WHERE dataset_id=? AND order_no=? AND line_no=? AND posted_on<=? ORDER BY posted_on,receipt_no,receipt_line_no""",
        (dataset_id, order_no, line_no, as_of),
    )
    return {**items[0], "receipts": [dict(r) for r in receipts]}


def case_network(c, who, as_of, version):
    """Read the bounded training fixture under the caller's normal order scope."""
    dataset = "cases-01"
    items = calculate(c, rows(c, who, dataset, as_of), as_of, version)
    by_line = {(r["order_no"], r["line_no"]): r for r in items}
    for r in items:
        r["receipts"] = []
    sql = """SELECT r.order_no,r.line_no,r.receipt_no,r.receipt_line_no,r.posted_on,r.qty,r.unit
             FROM receipt_lines r JOIN purchase_orders p USING(dataset_id,order_no)
             WHERE r.dataset_id=? AND r.posted_on<=?"""
    params = [dataset, as_of]
    if who.role == "buyer":
        sql += " AND p.buyer_id=?"
        params.append(who.subject)
    for order, line, receipt, detail, day, qty, unit in c.execute(
        sql + " ORDER BY r.posted_on,r.receipt_no,r.receipt_line_no", params
    ):
        by_line[order, line]["receipts"].append(
            dict(receipt_no=receipt, line_no=detail, posted_on=day, qty=qty, unit=unit)
        )
    return {"items": items}


def compare(c, who, dataset_id, as_of, from_version, to_version):
    items = rows(c, who, dataset_id, as_of)
    old, new = (calculate(c, items, as_of, v) for v in (from_version, to_version))
    added, removed, same = [], [], 0
    for a, b in zip(old, new, strict=True):
        if a["eligible"] != b["eligible"]:
            (added if b["eligible"] else removed).append({"before": a, "after": b})
        elif a["eligible"]:
            same += 1
    return {
        "dataset_id": dataset_id,
        "as_of": as_of,
        "from_version": from_version,
        "to_version": to_version,
        "added": added,
        "removed": removed,
        "unchanged_eligible_count": same,
    }
