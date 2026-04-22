import argparse
import csv
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path


MONEY_COLUMNS = {
    "amount": ["amount", "total", "check total", "net sales", "sale amount"],
    "void_amount": ["void amount", "void total", "total void", "voids"],
    "discount_amount": ["discount", "discount amount", "total discount"],
    "comp_amount": ["comp", "comp amount", "comps", "total comps"],
    "refund_amount": ["refund", "refund amount", "refunded", "total refund"],
}

TEXT_COLUMNS = {
    "employee": [
        "employee",
        "server",
        "cashier",
        "user",
        "staff",
        "created by",
        "closed by",
        "owner",
    ],
    "check_id": ["check", "check id", "ticket", "order id", "order number"],
    "datetime": [
        "datetime",
        "date time",
        "timestamp",
        "time",
        "opened at",
        "closed at",
        "business date",
        "date",
    ],
    "action": ["action", "event", "type", "transaction type", "status"],
    "reason": ["reason", "note", "comment", "details", "description"],
    "location": ["location", "restaurant", "store"],
}

ACTION_KEYWORDS = ["void", "comp", "discount", "refund", "no sale", "open item", "override"]


def keyword_present(text: str, keyword: str) -> bool:
    """Match keyword as a whole word/phrase to avoid substring false positives (e.g., comp in complaint)."""
    if not text or not keyword:
        return False
    phrase = re.escape(keyword).replace(r"\ ", r"\s+")
    pattern = re.compile(rf"\b{phrase}\b", re.IGNORECASE)
    return bool(pattern.search(text))


def normalize_header(header: str) -> str:
    return re.sub(r"\s+", " ", (header or "").strip().lower())


def parse_money(value: str) -> float:
    if value is None:
        return 0.0
    text = str(value).strip()
    if not text:
        return 0.0

    negative = text.startswith("(") and text.endswith(")")
    text = text.replace("$", "").replace(",", "").replace("(", "").replace(")", "")
    text = text.replace(" ", "")
    try:
        number = float(text)
        return -number if negative else number
    except ValueError:
        return 0.0


def parse_datetime(value: str):
    if not value:
        return None

    text = str(value).strip()
    if not text:
        return None

    common_formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%m/%d/%Y %H:%M:%S",
        "%m/%d/%Y %H:%M",
        "%m/%d/%Y %I:%M:%S %p",
        "%m/%d/%Y %I:%M %p",
        "%Y-%m-%d",
        "%m/%d/%Y",
    ]

    for fmt in common_formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def find_column(headers, aliases):
    normalized_headers = {h: normalize_header(h) for h in headers}
    for alias in aliases:
        alias_norm = normalize_header(alias)
        for original, normalized in normalized_headers.items():
            if alias_norm == normalized:
                return original
        for original, normalized in normalized_headers.items():
            if alias_norm in normalized:
                return original
    return None


def detect_columns(headers):
    detected = {}
    for key, aliases in MONEY_COLUMNS.items():
        detected[key] = find_column(headers, aliases)
    for key, aliases in TEXT_COLUMNS.items():
        detected[key] = find_column(headers, aliases)
    return detected


def load_rows_from_path(input_path: Path, excluded_paths=None, excluded_names=None):
    if not input_path.exists():
        raise RuntimeError(f"Input path not found: {input_path}")

    excluded_paths = {Path(p).resolve() for p in (excluded_paths or [])}
    excluded_names = {str(n).lower() for n in (excluded_names or [])}

    csv_files = []
    if input_path.is_file() and input_path.suffix.lower() == ".csv":
        csv_files.append(input_path)
    elif input_path.is_dir():
        csv_files.extend(sorted(input_path.rglob("*.csv")))

    all_rows = []
    for csv_file in csv_files:
        resolved = csv_file.resolve()
        if resolved in excluded_paths:
            continue
        if csv_file.name.lower() in excluded_names:
            continue
        with csv_file.open("r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            headers = reader.fieldnames or []
            if not headers:
                continue
            detected = detect_columns(headers)
            for row in reader:
                all_rows.append((csv_file.name, detected, row))
    return all_rows


def risk_flags(record, thresholds):
    score = 0
    flags = []

    amount = record["amount"]
    void_amount = record["void_amount"]
    discount_amount = record["discount_amount"]
    comp_amount = record["comp_amount"]
    refund_amount = record["refund_amount"]
    action_text = (record["action"] + " " + record["reason"]).lower()

    if void_amount >= thresholds["void_abs"]:
        score += 25
        flags.append(f"High void amount (${void_amount:.2f})")
    if amount > 0 and (void_amount / amount) >= thresholds["void_pct"]:
        score += 20
        flags.append(f"High void percentage ({(void_amount / amount) * 100:.1f}%)")

    if discount_amount >= thresholds["discount_abs"]:
        score += 20
        flags.append(f"High discount amount (${discount_amount:.2f})")
    if amount > 0 and (discount_amount / amount) >= thresholds["discount_pct"]:
        score += 15
        flags.append(f"High discount percentage ({(discount_amount / amount) * 100:.1f}%)")

    if comp_amount >= thresholds["comp_abs"]:
        score += 20
        flags.append(f"High comp amount (${comp_amount:.2f})")

    if refund_amount >= thresholds["refund_abs"]:
        score += 30
        flags.append(f"High refund amount (${refund_amount:.2f})")

    for keyword in ACTION_KEYWORDS:
        if keyword_present(action_text, keyword):
            score += 8
            flags.append(f"Keyword detected: {keyword}")
            break

    dt = record["datetime"]
    if dt is not None and 0 <= dt.hour < 5 and (void_amount + discount_amount + comp_amount + refund_amount) > 0:
        score += 15
        flags.append("After-hours adjustment (00:00-04:59)")

    return score, flags


def build_records(raw_rows):
    records = []
    for source_file, detected, row in raw_rows:
        def raw(col_key):
            col = detected.get(col_key)
            return str(row.get(col, "")).strip() if col else ""

        record = {
            "source_file": source_file,
            "employee": raw("employee") or "Unknown",
            "check_id": raw("check_id"),
            "datetime_raw": raw("datetime"),
            "datetime": parse_datetime(raw("datetime")),
            "action": raw("action"),
            "reason": raw("reason"),
            "location": raw("location"),
            "amount": parse_money(raw("amount")),
            "void_amount": parse_money(raw("void_amount")),
            "discount_amount": parse_money(raw("discount_amount")),
            "comp_amount": parse_money(raw("comp_amount")),
            "refund_amount": parse_money(raw("refund_amount")),
        }
        records.append(record)
    return records


def write_csv(path: Path, rows, fieldnames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def scan(input_path: Path, output_dir: Path, thresholds, min_score):
    suspicious_out = output_dir / "suspicious_transactions.csv"
    employee_out = output_dir / "employee_risk_summary.csv"
    raw_rows = load_rows_from_path(
        input_path,
        excluded_paths=[suspicious_out, employee_out],
        excluded_names=["suspicious_transactions.csv", "employee_risk_summary.csv"],
    )
    if not raw_rows:
        raise RuntimeError("No CSV data found. Provide a CSV file or folder containing CSV files.")

    records = build_records(raw_rows)

    suspicious_rows = []
    employee_rollup = defaultdict(lambda: {
        "rows_scanned": 0,
        "suspicious_rows": 0,
        "risk_score_total": 0,
        "void_total": 0.0,
        "discount_total": 0.0,
        "comp_total": 0.0,
        "refund_total": 0.0,
    })

    for record in records:
        employee = record["employee"]
        roll = employee_rollup[employee]
        roll["rows_scanned"] += 1
        roll["void_total"] += record["void_amount"]
        roll["discount_total"] += record["discount_amount"]
        roll["comp_total"] += record["comp_amount"]
        roll["refund_total"] += record["refund_amount"]

        score, flags = risk_flags(record, thresholds)
        if score >= min_score:
            roll["suspicious_rows"] += 1
            roll["risk_score_total"] += score
            suspicious_rows.append({
                "risk_score": score,
                "flags": "; ".join(flags),
                "source_file": record["source_file"],
                "employee": employee,
                "check_id": record["check_id"],
                "datetime": record["datetime_raw"],
                "location": record["location"],
                "action": record["action"],
                "reason": record["reason"],
                "amount": f"{record['amount']:.2f}",
                "void_amount": f"{record['void_amount']:.2f}",
                "discount_amount": f"{record['discount_amount']:.2f}",
                "comp_amount": f"{record['comp_amount']:.2f}",
                "refund_amount": f"{record['refund_amount']:.2f}",
            })

    suspicious_rows.sort(key=lambda x: x["risk_score"], reverse=True)

    employee_rows = []
    for employee, vals in employee_rollup.items():
        suspicious_rate = (vals["suspicious_rows"] / vals["rows_scanned"]) if vals["rows_scanned"] else 0.0
        employee_rows.append({
            "employee": employee,
            "rows_scanned": vals["rows_scanned"],
            "suspicious_rows": vals["suspicious_rows"],
            "suspicious_rate_pct": f"{suspicious_rate * 100:.2f}",
            "risk_score_total": vals["risk_score_total"],
            "void_total": f"{vals['void_total']:.2f}",
            "discount_total": f"{vals['discount_total']:.2f}",
            "comp_total": f"{vals['comp_total']:.2f}",
            "refund_total": f"{vals['refund_total']:.2f}",
        })

    employee_rows.sort(
        key=lambda x: (float(x["suspicious_rate_pct"]), x["risk_score_total"]),
        reverse=True,
    )

    write_csv(
        suspicious_out,
        suspicious_rows,
        [
            "risk_score",
            "flags",
            "source_file",
            "employee",
            "check_id",
            "datetime",
            "location",
            "action",
            "reason",
            "amount",
            "void_amount",
            "discount_amount",
            "comp_amount",
            "refund_amount",
        ],
    )
    write_csv(
        employee_out,
        employee_rows,
        [
            "employee",
            "rows_scanned",
            "suspicious_rows",
            "suspicious_rate_pct",
            "risk_score_total",
            "void_total",
            "discount_total",
            "comp_total",
            "refund_total",
        ],
    )

    return suspicious_out, employee_out, len(records), len(suspicious_rows)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Scan Toast export CSV files for theft-risk patterns and generate ranked reports."
    )
    parser.add_argument("input", help="Path to a CSV file or folder containing CSV files")
    parser.add_argument("--output", default="results/toast_theft_scan", help="Output folder path")
    parser.add_argument("--min-score", type=int, default=25, help="Minimum risk score to include in suspicious report")

    parser.add_argument("--void-abs", type=float, default=50.0, help="Absolute void amount threshold")
    parser.add_argument("--void-pct", type=float, default=0.25, help="Void percentage threshold (0.25 = 25%%)")
    parser.add_argument("--discount-abs", type=float, default=40.0, help="Absolute discount amount threshold")
    parser.add_argument("--discount-pct", type=float, default=0.30, help="Discount percentage threshold")
    parser.add_argument("--comp-abs", type=float, default=40.0, help="Absolute comp amount threshold")
    parser.add_argument("--refund-abs", type=float, default=50.0, help="Absolute refund amount threshold")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()

    thresholds = {
        "void_abs": args.void_abs,
        "void_pct": args.void_pct,
        "discount_abs": args.discount_abs,
        "discount_pct": args.discount_pct,
        "comp_abs": args.comp_abs,
        "refund_abs": args.refund_abs,
    }

    input_path = Path(args.input)
    output_dir = Path(args.output)

    suspicious_out, employee_out, total_rows, suspicious_count = scan(
        input_path=input_path,
        output_dir=output_dir,
        thresholds=thresholds,
        min_score=args.min_score,
    )

    print("Scan complete")
    print(f"Rows scanned: {total_rows}")
    print(f"Suspicious rows: {suspicious_count}")
    print(f"Transactions report: {suspicious_out}")
    print(f"Employee report: {employee_out}")


if __name__ == "__main__":
    main()
