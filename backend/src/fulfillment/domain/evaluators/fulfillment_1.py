from datetime import date, timedelta


def evaluate(line, as_of, grace_days):
    day = date.fromisoformat(as_of)
    promise = date.fromisoformat(line["promised_date"])
    deadline = promise + timedelta(days=grace_days)
    balance = max(line["ordered_qty"] - line["posted_qty"], 0)
    if line["order_cancelled_on"] and line["order_cancelled_on"] <= as_of:
        reason = "ORDER_CANCELLED"
    elif line["line_cancelled_on"] and line["line_cancelled_on"] <= as_of:
        reason = "LINE_CANCELLED"
    elif balance == 0:
        reason = "FULLY_RECEIVED"
    elif day <= promise:
        reason = "NOT_YET_DUE"
    elif day <= deadline:
        reason = "IN_GRACE_PERIOD"
    else:
        reason = "OVERDUE"
    return {
        **line,
        "outstanding_qty": balance,
        "deadline": deadline.isoformat(),
        "grace_days": grace_days,
        "reason": reason,
        "eligible": reason == "OVERDUE",
    }
