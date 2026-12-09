import csv
import sqlite3
from datetime import date
from ..db import Error, digest, root
from .versions import invalid, parse_yaml, publish

TABLES = {
    "suppliers": "supplier_code name",
    "purchase_orders": "order_no supplier_code buyer_id cancelled_on",
    "order_lines": "order_no line_no material_code ordered_qty unit promised_date cancelled_on",
    "receipt_lines": "receipt_no receipt_line_no order_no line_no posted_on qty unit",
}


def normalize(key, raw):
    if not raw and key == "cancelled_on":
        return None
    if not raw or not raw.strip():
        raise ValueError(key)
    if key in ("line_no", "receipt_line_no", "qty", "ordered_qty"):
        number = int(raw)
        if not 0 < number < 2**63:
            raise ValueError(key)
        return number
    if key in ("cancelled_on", "posted_on", "promised_date"):
        return date.fromisoformat(raw).isoformat()
    return raw.strip()


def seal(c, folder):
    manifest = parse_yaml((folder / "manifest.yaml").read_text("utf-8"))
    if not isinstance(manifest, dict) or manifest.keys() != {
        "dataset_id",
        "min_as_of",
        "max_as_of",
        "initial_business_date",
    }:
        invalid("manifest.yaml")
    dataset = manifest["dataset_id"]
    if type(dataset) is not str or not dataset.strip():
        invalid("manifest.dataset_id")
    for key in ("min_as_of", "max_as_of", "initial_business_date"):
        try:
            manifest[key] = date.fromisoformat(str(manifest[key])).isoformat()
        except ValueError:
            invalid("manifest." + key)
    if (
        not manifest["min_as_of"]
        <= manifest["initial_business_date"]
        <= manifest["max_as_of"]
    ):
        invalid("manifest.initial_business_date")
    content, rows = {}, {}
    for table, header in TABLES.items():
        columns = header.split()
        rows[table] = []
        with (folder / f"{table}.csv").open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != columns:
                invalid(f"{table}.csv:1")
            for row in reader:
                try:
                    if None in row:
                        raise ValueError("多余字段")
                    values = [normalize(k, row[k]) for k in columns]
                except (ValueError, TypeError) as exc:
                    invalid(f"{table}.csv:{reader.line_num} {exc}")
                rows[table].append((reader.line_num, values))
        content[table] = sorted(
            [values for _, values in rows[table]], key=lambda r: tuple(r[:2])
        )
    checksum = digest({"manifest": manifest, **content})
    old = c.execute(
        "SELECT digest FROM dataset WHERE dataset_id=?", (dataset,)
    ).fetchone()
    if old and old[0] != checksum:
        raise Error(409, "CONTENT_CONFLICT", f"数据集 {dataset} 内容冲突")
    if not old:
        c.execute(
            "INSERT INTO dataset(dataset_id,min_as_of,max_as_of,digest) VALUES(?,?,?,?)",
            (dataset, manifest["min_as_of"], manifest["max_as_of"], checksum),
        )
        for table, records in rows.items():
            for n, values in records:
                placeholders = ",".join("?" for _ in range(1 + len(values)))
                try:
                    c.execute(
                        f"INSERT INTO {table} VALUES({placeholders})",
                        (dataset, *values),
                    )
                except sqlite3.IntegrityError as exc:
                    invalid(f"{table}.csv:{n} {exc}")
        c.execute(
            "UPDATE dataset SET sealed_at=CURRENT_TIMESTAMP WHERE dataset_id=?",
            (dataset,),
        )
    return manifest


def init_demo(c):
    m = seal(c, root() / "fixtures/demo-01")
    seal(c, root() / "fixtures/cases-01")
    for version in ("v1", "v2"):
        publish(
            c,
            (root() / f"ontology/procurement_fulfillment/{version}.yaml").read_text(
                "utf-8"
            ),
        )
    c.execute(
        "INSERT INTO environment VALUES(1,?,?,'v1',1,1) ON CONFLICT(id) DO NOTHING",
        (m["dataset_id"], m["initial_business_date"]),
    )
