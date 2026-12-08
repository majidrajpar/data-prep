"""Time the data-prep cleaner on the dirty samples and on scaled payment files."""

from __future__ import annotations

import shutil
import sys
import tempfile
import time
from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from catalog import load_types  # noqa: E402
from cleaner import prepare  # noqa: E402
from generate_dirty_data import build_dirty_dataset  # noqa: E402

PAYMENT_MAP = {
    "vendor_name": "Supplier",
    "invoice_number": "Invoice #",
    "invoice_date": "Invoice Date",
    "amount": "Amount",
    "currency": "Curr",
    "payment_date": "Payment Date",
    "status": "Invoice Status",
}
ORDER_MAP = {
    "order_id": "Order Ref",
    "order_date": "Ordered",
    "product": "Product Name",
    "quantity": "Qty",
    "unit_price": "Unit Price",
    "region": "Sales Region",
    "status": "Order Status",
}
HEADCOUNT_MAP = {
    "employee_id": "Employee No",
    "full_name": "Employee",
    "department": "Dept",
    "hire_date": "Hire",
    "status": "Employment Status",
    "termination_date": "Termination",
}
JOBS = {
    "vendor_payments.csv": ("vendor_payments", PAYMENT_MAP),
    "sales_orders.csv": ("sales_orders", ORDER_MAP),
    "hr_headcount.csv": ("hr_headcount", HEADCOUNT_MAP),
}


def bench_file(label: str, path: Path, spec: dict, mapping: dict[str, str]) -> dict:
    started = time.perf_counter()
    frame = pd.read_csv(path, dtype=str, keep_default_na=False)
    read_done = time.perf_counter()
    result = prepare(frame, spec, mapping)
    clean_done = time.perf_counter()
    out_dir = Path(tempfile.mkdtemp())
    try:
        result["clean"].to_csv(out_dir / "clean.csv", index=False)
        result["log"].to_csv(out_dir / "prep_log.csv", index=False)
        result["quarantine"].to_csv(out_dir / "quarantine.csv", index=False)
        written = sum(item.stat().st_size for item in out_dir.iterdir())
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    finished = time.perf_counter()
    rows = int(len(frame))
    total_s = finished - started
    return {
        "label": label,
        "rows": rows,
        "kept": result["summary"]["rows_kept"],
        "quarantined": result["summary"]["rows_quarantined"],
        "read_ms": (read_done - started) * 1000,
        "clean_ms": (clean_done - read_done) * 1000,
        "write_ms": (finished - clean_done) * 1000,
        "total_ms": total_s * 1000,
        "rows_per_s": rows / total_s if total_s else 0,
        "size_kb": written / 1024,
    }


def _scale_payments(source: Path, rows: int) -> Path:
    """Repeat one valid payment, then plant five known failures at the top."""
    sample = pd.read_csv(source, dtype=str, keep_default_na=False)
    valid = sample[sample["Invoice #"] == "INV-101"].iloc[0]
    scaled = pd.DataFrame([valid.to_dict()] * rows)
    scaled["Invoice #"] = [f"INV-{i:07d}" for i in range(rows)]
    scaled.loc[0, "Invoice #"] = ""
    scaled.loc[1, "Invoice #"] = "   "
    scaled.loc[2, "Invoice Date"] = "not-a-date"
    scaled.loc[3, "Amount"] = "n/a"
    scaled.loc[5, "Invoice #"] = scaled.loc[4, "Invoice #"]
    out = Path(tempfile.mkdtemp()) / "vendor_payments.csv"
    scaled.to_csv(out, index=False)
    return out


def main() -> None:
    dirty_dir = build_dirty_dataset()
    catalog = load_types(BASE_DIR / "types")
    results = []
    for name, (type_id, mapping) in JOBS.items():
        results.append(bench_file(f"Dirty {name}", dirty_dir / name, catalog[type_id], mapping))

    spec = catalog["vendor_payments"]
    for rows in (1_000, 10_000, 50_000):
        path = _scale_payments(dirty_dir / "vendor_payments.csv", rows)
        try:
            results.append(bench_file(f"Payments {rows:,}", path, spec, PAYMENT_MAP))
        finally:
            shutil.rmtree(path.parent, ignore_errors=True)

    header = f"{'Label':<28} {'Rows':>8} {'Kept':>8} {'Quar.':>8} {'Read':>8} {'Clean':>8} {'Write':>8} {'Total':>8} {'Rows/s':>10}"
    print(header)
    print("-" * len(header))
    for row in results:
        print(
            f"{row['label']:<28} {row['rows']:8d} {row['kept']:8d} {row['quarantined']:8d} "
            f"{row['read_ms']:7.1f} {row['clean_ms']:7.1f} {row['write_ms']:7.1f} "
            f"{row['total_ms']:7.1f} {row['rows_per_s']:10,.0f}"
        )


if __name__ == "__main__":
    main()
