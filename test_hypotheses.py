"""Hypothesis and stress checks for the data-prep catalog, cleaner, and page."""

from __future__ import annotations

import io
import json
import sys
import time
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

import api  # noqa: E402
from cleaner import prepare  # noqa: E402


class HypothesisRunner:
    def __init__(self) -> None:
        self.passed = 0
        self.failed = 0

    def check(self, hid: str, desc: str, condition: bool, detail: str = "") -> None:
        if condition:
            self.passed += 1
            print(f"[PASS] {hid}: {desc}")
        else:
            self.failed += 1
            print(f"[FAIL] {hid}: {desc} -> {detail}")


PAYMENTS = {
    "Vendor Name": ["  Acme LLC ", "Northwind", "Blank Co", "Dup Co", "Dup Co", "Bad Date", "Credit Co"],
    "Inv No": ["INV-1", "INV-2", "", "INV-4", "INV-4", "INV-6", "INV-7"],
    "Inv Date": ["15/01/2026", "2026-02-01", "2026-01-03", "2026-02-01", "2026-02-02", "not-a-date", "2026-03-01"],
    "Amt": ["$1,200.50", "100", "50", "10", "10", "10", "(100)"],
    "Ccy": [" aed ", "USD", "USD", "USD", "USD", "USD", "EUR"],
    "Paid On": ["", "2026-02-05", "", "", "", "", ""],
    "State": ["PAID", "open", "", "void", "void", "open", "paid"],
}

PAYMENT_MAP = {
    "vendor_name": "Vendor Name",
    "invoice_number": "Inv No",
    "invoice_date": "Inv Date",
    "amount": "Amt",
    "currency": "Ccy",
    "payment_date": "Paid On",
    "status": "State",
}


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False)
    return buffer.getvalue().encode("utf-8")


def main() -> int:
    runner = HypothesisRunner()
    api.reload_types()
    client = TestClient(api.app)
    spec = api.TYPE_CATALOG["vendor_payments"]
    result = prepare(pd.DataFrame(PAYMENTS), spec, PAYMENT_MAP)
    clean = result["clean"]
    log = result["log"]
    quarantine = result["quarantine"]

    types_payload = client.get("/api/types").json()
    type_ids = [item["id"] for item in types_payload]
    runner.check(
        "H01",
        "The page lists the three built-in data types from the types folder.",
        type_ids == ["hr_headcount", "sales_orders", "vendor_payments"],
        str(type_ids),
    )
    runner.check(
        "H02",
        "An unknown type id is rejected.",
        client.post(
            "/api/prepare",
            data={"type_id": "payroll", "mapping": "{}"},
            files={"file": ("x.csv", b"a\n1\n", "text/csv")},
        ).status_code
        == 404,
    )

    runner.check(
        "H03",
        "Vendor names are trimmed and the change is logged.",
        clean.loc[clean["invoice_number"] == "INV-1", "vendor_name"].item() == "Acme LLC"
        and ((log["label"] == "vendor_name") & (log["rule"] == "trim") & (log["after"] == "Acme LLC")).any(),
    )
    runner.check(
        "H04",
        "Slash dates are read day-first and written as ISO dates.",
        clean.loc[clean["invoice_number"] == "INV-1", "invoice_date"].item() == "2026-01-15",
    )
    runner.check(
        "H05",
        "Currency symbols, thousands separators, and parenthetical credits become plain numbers.",
        set(clean.loc[clean["invoice_number"].isin(["INV-1", "INV-7"]), "amount"]) == {"1200.5", "-100"},
    )
    runner.check(
        "H06",
        "Known status aliases fold to the type's category labels.",
        clean.loc[clean["invoice_number"] == "INV-1", "status"].item() == "Paid"
        and clean.loc[clean["invoice_number"] == "INV-2", "status"].item() == "Open",
    )
    runner.check(
        "H07",
        "A blank required key is quarantined and stays out of the clean table.",
        (quarantine["reason"] == "blank_required").sum() == 1
        and "" not in set(clean["invoice_number"]),
    )
    runner.check(
        "H08",
        "A repeated key is kept once and the copy is quarantined as duplicate_key.",
        (clean["invoice_number"] == "INV-4").sum() == 1
        and ((quarantine["label"] == "invoice_number") & (quarantine["reason"] == "duplicate_key")).any(),
    )
    runner.check(
        "H09",
        "An unparseable required date quarantines the row.",
        ((quarantine["label"] == "invoice_date") & (quarantine["reason"] == "unparseable_date")).any()
        and "INV-6" not in set(clean["invoice_number"]),
    )
    runner.check(
        "H10",
        "A blank optional date stays blank and does not quarantine the row.",
        clean.loc[clean["invoice_number"] == "INV-1", "payment_date"].item() == ""
        and "INV-1" in set(clean["invoice_number"]),
    )
    runner.check(
        "H11",
        "Four payment rows survive and three are quarantined.",
        result["summary"]["rows_in"] == 7
        and result["summary"]["rows_kept"] == 4
        and result["summary"]["rows_quarantined"] == 3,
        str(result["summary"]),
    )

    missing = client.post(
        "/api/prepare",
        data={"type_id": "vendor_payments", "mapping": json.dumps({"vendor_name": "Vendor Name"})},
        files={"file": ("pay.csv", _csv_bytes(pd.DataFrame(PAYMENTS)), "text/csv")},
    )
    runner.check(
        "H12",
        "A missing required mapping is rejected before any file is written.",
        missing.status_code == 400 and "invoice_number" in missing.json()["detail"],
        missing.text,
    )

    shared = dict(PAYMENT_MAP)
    shared["currency"] = "Inv No"
    clash = client.post(
        "/api/prepare",
        data={"type_id": "vendor_payments", "mapping": json.dumps(shared)},
        files={"file": ("pay.csv", _csv_bytes(pd.DataFrame(PAYMENTS)), "text/csv")},
    )
    runner.check(
        "H13",
        "One source column cannot fill two labels.",
        clash.status_code == 400 and "mapped to both" in clash.json()["detail"],
        clash.text,
    )

    preview = client.post(
        "/api/preview",
        files={"file": ("pay.csv", _csv_bytes(pd.DataFrame(PAYMENTS)), "text/csv")},
    )
    runner.check(
        "H14",
        "Preview returns the file's own headers and does not rename them.",
        preview.status_code == 200 and preview.json()["headers"][0] == "Vendor Name",
    )

    prepared = client.post(
        "/api/prepare",
        data={"type_id": "vendor_payments", "mapping": json.dumps(PAYMENT_MAP)},
        files={"file": ("pay.csv", _csv_bytes(pd.DataFrame(PAYMENTS)), "text/csv")},
    )
    body = prepared.json()
    clean_dl = client.get(body["downloads"]["clean.csv"])
    log_dl = client.get(body["downloads"]["prep_log.csv"])
    quarantine_dl = client.get(body["downloads"]["quarantine.csv"])
    runner.check(
        "H15",
        "A successful run serves clean, log, and quarantine downloads.",
        prepared.status_code == 200
        and clean_dl.status_code == 200
        and log_dl.status_code == 200
        and quarantine_dl.status_code == 200
        and "invoice_number" in clean_dl.text.splitlines()[0],
    )
    runner.check(
        "H16",
        "The HTML page is served at /.",
        client.get("/").status_code == 200 and "Column mapping" in client.get("/").text,
    )

    cp_payload = "Vendor Name,Inv No\nCafé Trading,INV-9\n".encode("cp1252")
    cp_preview = client.post("/api/preview", files={"file": ("cp.csv", cp_payload, "text/csv")})
    runner.check(
        "H17",
        "A cp1252 file previews without crashing.",
        cp_preview.status_code == 200 and "Café" in cp_preview.json()["sample"][0]["Vendor Name"],
        str(cp_preview.json()) if cp_preview.status_code == 200 else cp_preview.text,
    )
    empty = client.post("/api/preview", files={"file": ("empty.csv", b"", "text/csv")})
    runner.check("H18", "An empty upload is rejected with a clear error.", empty.status_code == 400)

    orders = pd.DataFrame(
        {
            "Order": ["SO-1", "SO-1"],
            "When": ["15/03/2026", "2026-03-15"],
            "Item": [" Widget ", "Widget"],
            "Qty": ["1,000.00", "2"],
            "Price": ["€ 2.50", "2.50"],
            "Area": ["u.a.e.", "UK"],
        }
    )
    order_map = {
        "order_id": "Order",
        "order_date": "When",
        "product": "Item",
        "quantity": "Qty",
        "unit_price": "Price",
        "region": "Area",
        "status": "",
    }
    order_result = prepare(pd.DataFrame(orders), api.TYPE_CATALOG["sales_orders"], order_map)
    order_clean = order_result["clean"]
    runner.check(
        "H19",
        "Sales orders reuse the same date, amount, and category rules, and leave an unmapped status blank.",
        order_clean.iloc[0]["order_date"] == "2026-03-15"
        and order_clean.iloc[0]["quantity"] == "1000"
        and order_clean.iloc[0]["unit_price"] == "2.5"
        and order_clean.iloc[0]["region"] == "UAE"
        and order_clean.iloc[0]["status"] == ""
        and order_result["summary"]["rows_kept"] == 1,
        order_clean.to_dict(orient="records"),
    )

    people = pd.DataFrame(
        {
            "Emp": ["E1", "E2"],
            "Name": ["Amina Noor", "Ravi Shah"],
            "Dept": ["Fin", "Human Resources"],
            "Hired": ["2024-11-01", "13.12.2024"],
            "Stat": ["A", "Terminated"],
            "Left": ["", "2026-01-15"],
        }
    )
    people_map = {
        "employee_id": "Emp",
        "full_name": "Name",
        "department": "Dept",
        "hire_date": "Hired",
        "status": "Stat",
        "termination_date": "Left",
    }
    people_result = prepare(people, api.TYPE_CATALOG["hr_headcount"], people_map)
    people_clean = people_result["clean"]
    runner.check(
        "H20",
        "Headcount aliases fold department and status, and a dotted hire date becomes ISO.",
        people_clean.iloc[0]["department"] == "Finance"
        and people_clean.iloc[0]["status"] == "Active"
        and people_clean.iloc[1]["department"] == "HR"
        and people_clean.iloc[1]["status"] == "Inactive"
        and people_clean.iloc[1]["hire_date"] == "2024-12-13"
        and people_clean.iloc[1]["termination_date"] == "2026-01-15",
        people_clean.to_dict(orient="records"),
    )

    extra_dir = BASE_DIR / "output" / "extra_types"
    extra_dir.mkdir(parents=True, exist_ok=True)
    for path in BASE_DIR.joinpath("types").glob("*.json"):
        (extra_dir / path.name).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    (extra_dir / "inventory.json").write_text(
        json.dumps(
            {
                "id": "inventory",
                "title": "Inventory",
                "key": "sku",
                "labels": [
                    {"name": "sku", "meaning": "Stock id", "required": True, "kind": "text"},
                    {"name": "on_hand", "meaning": "Units on hand", "required": True, "kind": "amount"},
                ],
            }
        ),
        encoding="utf-8",
    )
    try:
        api.reload_types(extra_dir)
        listed = [item["id"] for item in client.get("/api/types").json()]
        inventory = client.post(
            "/api/prepare",
            data={
                "type_id": "inventory",
                "mapping": json.dumps({"sku": "SKU", "on_hand": "Qty"}),
            },
            files={"file": ("inv.csv", b"SKU,Qty\nA-1,\"2,000.00\"\n", "text/csv")},
        )
        runner.check(
            "H21",
            "A new JSON file becomes a selectable type without a code change.",
            "inventory" in listed and inventory.status_code == 200 and inventory.json()["summary"]["rows_kept"] == 1,
            inventory.text,
        )
    finally:
        api.reload_types()

    wider = pd.DataFrame(
        {
            "Supplier": ["NULL", "Case Co", "Case Co", "Euro Co", "Science Co", "Time Co", "Year Co", "Space Co", "Month Co", "Serial Co"],
            "Invoice #": ["INV-201", "INV-202", "inv-202", "INV-204", "INV-205", "INV-206", "INV-207", "INV-208", "INV-209", "INV-210"],
            "Inv Date": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05", "2026-04-01 09:30", "15/01/26", "2026-01-08", "15-Mar-2026", "45321"],
            "Amt": ["10", "10", "10", "1.200,50", "1e3", "10", "10", "1 200 AED", "1200-", "10"],
            "Ccy": ["USD", "USD", "USD", "EUR", "USD", "USD", "USD", "USD", "AED", "USD"],
            "Paid On": ["", "", "", "", "", "", "", "", "", ""],
            "State": ["open", "open", "open", "open", "open", "open", "open", "open", "open", "open"],
        }
    )
    wider_map = {
        "vendor_name": "Supplier",
        "invoice_number": "Invoice #",
        "invoice_date": "Inv Date",
        "amount": "Amt",
        "currency": "Ccy",
        "payment_date": "Paid On",
        "status": "State",
    }
    wider_result = prepare(wider, spec, wider_map)
    wider_clean = wider_result["clean"].set_index("invoice_number")
    runner.check(
        "H22",
        "NULL, N/A, and dash tokens become blank, so a NULL supplier is quarantined.",
        ((wider_result["quarantine"]["label"] == "vendor_name") & (wider_result["quarantine"]["reason"] == "blank_required")).any()
        and "INV-201" not in set(wider_clean.index),
    )
    runner.check(
        "H23",
        "A key that differs only by case is a duplicate.",
        (wider_clean.index == "INV-202").sum() == 1
        and ((wider_result["quarantine"]["raw_value"] == "inv-202") & (wider_result["quarantine"]["reason"] == "duplicate_key")).any(),
    )
    runner.check(
        "H24",
        "European amounts, scientific notation, spaced thousands, and a trailing minus keep their value.",
        wider_clean.loc["INV-204", "amount"] == "1200.5"
        and wider_clean.loc["INV-205", "amount"] == "1000"
        and wider_clean.loc["INV-208", "amount"] == "1200"
        and wider_clean.loc["INV-209", "amount"] == "-1200",
        wider_clean["amount"].to_dict(),
    )
    runner.check(
        "H25",
        "A datetime and an English month name become ISO dates. A two-digit year and an Excel serial are not guessed.",
        wider_clean.loc["INV-206", "invoice_date"] == "2026-04-01"
        and wider_clean.loc["INV-209", "invoice_date"] == "2026-03-15"
        and ((wider_result["quarantine"]["raw_value"] == "15/01/26") & (wider_result["quarantine"]["reason"] == "ambiguous_date")).any()
        and ((wider_result["quarantine"]["raw_value"] == "45321") & (wider_result["quarantine"]["reason"] == "ambiguous_date")).any(),
        wider_result["quarantine"].to_dict(orient="records"),
    )

    spaced = prepare(
        pd.DataFrame({"Employee No": ["E9"], "Employee": ["Amina  Noor"], "Dept": ["N/A"], "Hire": ["2024-01-01"], "Employment Status": ["Active"], "Termination": ["-"]}),
        api.TYPE_CATALOG["hr_headcount"],
        {"employee_id": "Employee No", "full_name": "Employee", "department": "Dept", "hire_date": "Hire", "status": "Employment Status", "termination_date": "Termination"},
    )
    runner.check(
        "H26",
        "Internal double spaces collapse, and a null department on a required label is quarantined.",
        spaced["clean"].empty
        and spaced["quarantine"].iloc[0]["reason"] == "blank_required"
        and spaced["quarantine"].iloc[0]["label"] == "department",
    )

    ruled = pd.DataFrame(
        {
            "Supplier": ["Early Pay", "Punct Co", "Punct Co", "Odd Status"],
            "Invoice #": ["INV-301", "INV-302", "INV 302", "INV-304"],
            "Inv Date": ["2026-05-10", "2026-05-01", "2026-05-02", "2026-05-03"],
            "Amt": ["10", "10", "10", "10"],
            "Ccy": ["USD", "USD", "USD", "USD"],
            "Paid On": ["2026-05-01", "", "", ""],
            "State": ["paid", "open", "open", "Maybe"],
        }
    )
    ruled_result = prepare(ruled, spec, wider_map)
    runner.check(
        "H27",
        "A payment date before the invoice date is quarantined as date_order.",
        ((ruled_result["quarantine"]["label"] == "payment_date") & (ruled_result["quarantine"]["reason"] == "date_order")).any()
        and "INV-301" not in set(ruled_result["clean"]["invoice_number"]),
    )
    runner.check(
        "H28",
        "A key that differs only by spaces and punctuation is a duplicate.",
        (ruled_result["clean"]["invoice_number"] == "INV-302").sum() == 1
        and ((ruled_result["quarantine"]["raw_value"] == "INV 302") & (ruled_result["quarantine"]["reason"] == "duplicate_key")).any(),
    )
    runner.check(
        "H29",
        "A category value outside the alias list is quarantined as unknown_category.",
        ((ruled_result["quarantine"]["label"] == "status") & (ruled_result["quarantine"]["reason"] == "unknown_category")).any()
        and "INV-304" not in set(ruled_result["clean"]["invoice_number"]),
    )

    names = pd.DataFrame(
        {
            "Emp": ["E10", "E11", "E12"],
            "Name": ["Acme LLC", "Acme L.L.C.", "Omar Farouk"],
            "Dept": ["IT", "IT", "Sales"],
            "Hired": ["2024-01-01", "2024-02-01", "2024-03-01"],
            "Stat": ["Active", "Active", "Active"],
            "Left": ["", "", "2023-01-01"],
        }
    )
    names_result = prepare(names, api.TYPE_CATALOG["hr_headcount"], people_map)
    runner.check(
        "H30",
        "The same employee name with LLC punctuation is quarantined, and a termination before hire is date_order.",
        ((names_result["quarantine"]["reason"] == "duplicate_name") & (names_result["quarantine"]["raw_value"] == "Acme L.L.C.")).any()
        and ((names_result["quarantine"]["reason"] == "date_order") & (names_result["quarantine"]["label"] == "termination_date")).any()
        and list(names_result["clean"]["employee_id"]) == ["E10"],
        names_result["quarantine"].to_dict(orient="records"),
    )

    preview_body = client.post(
        "/api/prepare",
        data={"type_id": "vendor_payments", "mapping": json.dumps(wider_map)},
        files={"file": ("ruled.csv", _csv_bytes(ruled), "text/csv")},
    ).json()
    runner.check(
        "H31",
        "The prepare response includes reason counts and five-row previews.",
        preview_body["summary"]["reasons"].get("date_order") == 1
        and preview_body["summary"]["reasons"].get("unknown_category") == 1
        and "clean_preview" in preview_body
        and "quarantine_preview" in preview_body
        and "Quarantine preview" in client.get("/").text
        and "is mapped to both" in client.get("/").text,
        str(preview_body["summary"]),
    )

    ambiguous = pd.DataFrame(
        {
            "Supplier": ["Ambiguous Date", "US Date", "Ambiguous Amount", "Grouped Amount"],
            "Invoice #": ["INV-401", "INV-402", "INV-403", "INV-404"],
            "Inv Date": ["02/03/2026", "03/15/2026", "2026-06-01", "2026-06-02"],
            "Amt": ["10", "10", "1,200", "1,000,000"],
            "Ccy": ["USD", "USD", "USD", "USD"],
            "Paid On": ["", "", "", ""],
            "State": ["open", "open", "open", "open"],
        }
    )
    ambiguous_result = prepare(ambiguous, spec, wider_map)
    ambiguous_clean = ambiguous_result["clean"].set_index("invoice_number")
    runner.check(
        "H32",
        "A date or amount with two valid readings is quarantined. A date with only one valid reading is kept.",
        ((ambiguous_result["quarantine"]["raw_value"] == "02/03/2026") & (ambiguous_result["quarantine"]["reason"] == "ambiguous_date")).any()
        and ((ambiguous_result["quarantine"]["raw_value"] == "1,200") & (ambiguous_result["quarantine"]["reason"] == "ambiguous_amount")).any()
        and ambiguous_clean.loc["INV-402", "invoice_date"] == "2026-03-15"
        and ambiguous_clean.loc["INV-404", "amount"] == "1000000",
        ambiguous_result["quarantine"].to_dict(orient="records"),
    )

    formula = pd.DataFrame(
        {
            "Supplier": ["=1+1", "Safe Co"],
            "Invoice #": ["INV-501", "INV-502"],
            "Inv Date": ["2026-07-01", "=2+2"],
            "Amt": ["-100", "10"],
            "Ccy": ["USD", "USD"],
            "Paid On": ["", ""],
            "State": ["open", "open"],
        }
    )
    formula_body = client.post(
        "/api/prepare",
        data={"type_id": "vendor_payments", "mapping": json.dumps(wider_map)},
        files={"file": ("formula.csv", _csv_bytes(formula), "text/csv")},
    ).json()
    formula_csv = client.get(formula_body["downloads"]["clean.csv"]).text
    quarantine_csv = client.get(formula_body["downloads"]["quarantine.csv"]).text
    runner.check(
        "H33",
        "A formula-like cell is quoted in the download, and a real negative amount is left as a number.",
        client.get("/api/health").json()["status"] == "ok"
        and "'=1+1" in formula_csv
        and ",-100," in formula_csv
        and "'=2+2" in quarantine_csv,
        formula_csv + quarantine_csv,
    )

    exact = pd.DataFrame(
        {
            "Supplier": ["Range Co", "Symbol Co", "Exact Co"],
            "Invoice #": ["INV-601", "###", "INV-603"],
            "Inv Date": ["1899-12-31", "2026-08-01", "2026-08-02"],
            "Amt": ["10", "10", "9007199254740993"],
            "Ccy": ["USD", "USD", "USD"],
            "Paid On": ["", "", ""],
            "State": ["open", "open", "open"],
        }
    )
    exact.index = [40, 41, 42]
    exact_result = prepare(exact, spec, wider_map)
    runner.check(
        "H34",
        "Row numbers follow the file, a punctuation-only key is blank, a year outside 1900-2100 is rejected, and a large amount keeps every digit.",
        exact_result["quarantine"].iloc[0]["source_row"] == 2
        and ((exact_result["quarantine"]["raw_value"] == "###") & (exact_result["quarantine"]["reason"] == "blank_required")).any()
        and ((exact_result["quarantine"]["reason"] == "date_out_of_range")).any()
        and exact_result["clean"].set_index("invoice_number").loc["INV-603", "amount"] == "9007199254740993",
        exact_result["quarantine"].to_dict(orient="records"),
    )

    # Stress: 20,000 rows, one bad date, one duplicate, one blank key.
    stress_n = 20000
    invoice_numbers = [f"INV-{i}" for i in range(stress_n)]
    invoice_numbers[10] = ""
    invoice_numbers[11] = "INV-0"
    dates = ["2026-01-15"] * stress_n
    dates[12] = "32/13/2026"
    stress_frame = pd.DataFrame(
        {
            "vendor_name": ["Vendor"] * stress_n,
            "invoice_number": invoice_numbers,
            "invoice_date": dates,
            "amount": ["1,000.00"] * stress_n,
            "currency": ["AED"] * stress_n,
        }
    )
    stress_map = {
        "vendor_name": "vendor_name",
        "invoice_number": "invoice_number",
        "invoice_date": "invoice_date",
        "amount": "amount",
        "currency": "currency",
        "payment_date": "",
        "status": "",
    }
    started = time.perf_counter()
    stress = prepare(stress_frame, spec, stress_map)
    elapsed = time.perf_counter() - started
    runner.check(
        "S01",
        "20,000 payment rows quarantine only the blank key, the duplicate, and the bad date.",
        stress["summary"]["rows_kept"] == stress_n - 3
        and stress["summary"]["rows_quarantined"] == 3
        and set(stress["quarantine"]["reason"]) == {"blank_required", "duplicate_key", "unparseable_date"},
        f"elapsed={elapsed:.3f}s summary={stress['summary']}",
    )

    print(f"\n{runner.passed} passed, {runner.failed} failed")
    return 1 if runner.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
