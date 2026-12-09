import json
import re
import yaml
from yaml.tokens import AliasToken, AnchorToken
from ..db import Error, canonical, digest, one
from ..domain.evaluators.fulfillment_1 import evaluate

REGISTRY = {"fulfillment_1": evaluate}
RELATIONS = [
    {"from": "PurchaseOrder", "field": "supplier_code", "to": "Supplier"},
    {"from": "OrderLine", "field": "order_no", "to": "PurchaseOrder"},
    {"from": "ReceiptLine", "field": "order_line_id", "to": "OrderLine"},
]
SHAPE = {
    "ontology": "procurement_fulfillment",
    "version": str,
    "definition_schema": 1,
    "evaluator_revision": "fulfillment_1",
    "entities": ["Supplier", "PurchaseOrder", "OrderLine", "ReceiptLine"],
    "relations": RELATIONS,
    "concepts": {
        "outstanding_quantity": {"evaluator": "ordered_minus_posted_receipts"},
        "overdue_for_followup": {
            "evaluator": "open_line_with_balance_after_deadline",
            "date_basis": "promised_delivery_date",
            "grace_calendar_days": int,
        },
    },
    "actions": {
        "create_followup_draft": {
            "subject": "OrderLine",
            "permission": "procurement.followup.write",
            "requires": "overdue_for_followup",
            "human_confirmation": True,
        }
    },
}


def invalid(path):
    raise Error(422, "INVALID_INPUT", f"字段无效：{path}", fields=[path])


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node)
            if type(key) is not str or key in result:
                invalid(f"line {key_node.start_mark.line + 1}.{key}")
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def parse_yaml(source):
    try:
        if len(source) > 65536 or any(
            isinstance(t, (AliasToken, AnchorToken)) for t in yaml.scan(source)
        ):
            invalid("yaml")
        return yaml.load(source, Loader=UniqueLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise Error(422, "INVALID_INPUT", str(exc)) from exc


def validate(value, shape, path):
    if isinstance(shape, type):
        if type(value) is not shape:
            invalid(path)
    elif type(value) is not type(shape):
        invalid(path)
    elif isinstance(shape, dict):
        for k in set(value) ^ set(shape):
            invalid(f"{path}.{k}")
        for k, child in shape.items():
            validate(value[k], child, f"{path}.{k}")
    elif isinstance(shape, list):
        if len(value) != len(shape):
            invalid(path)
        for i, child in enumerate(shape):
            validate(value[i], child, f"{path}[{i}]")
    elif value != shape:
        invalid(path)


def publish(c, source):
    data = parse_yaml(source)
    validate(data, SHAPE, "definition")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", data["version"]):
        invalid("version")
    if (
        not 0
        <= data["concepts"]["overdue_for_followup"]["grace_calendar_days"]
        <= 365000
    ):
        invalid("concepts.overdue_for_followup.grace_calendar_days")
    key, checksum = data["version"], digest(data)
    old = c.execute("SELECT digest FROM version WHERE version=?", (key,)).fetchone()
    if old and old[0] != checksum:
        raise Error(409, "CONTENT_CONFLICT", f"版本 {key} 已发布且内容不同")
    if not old:
        c.execute(
            "INSERT INTO version(version,definition,digest) VALUES(?,?,?)",
            (key, canonical(data), checksum),
        )
    return {"version": key, "digest": checksum}


def schema(c, version):
    return json.loads(
        one(c, "SELECT definition FROM version WHERE version=?", (version,))[
            "definition"
        ]
    )
