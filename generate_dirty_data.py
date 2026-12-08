"""Write messy CSVs for the three built-in data types.

Headers do not match the catalog labels, so a test has to map them.
"""

from pathlib import Path

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "dirty_data"


def build_dirty_dataset(out_dir: Path | None = None) -> Path:
    target = out_dir or OUT_DIR
    target.mkdir(parents=True, exist_ok=True)
    _payments().to_csv(target / "vendor_payments.csv", index=False)
    _orders().to_csv(target / "sales_orders.csv", index=False)
    _headcount().to_csv(target / "hr_headcount.csv", index=False)
    return target


def _payments() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Supplier": "  Acme LLC ", "Invoice #": "INV-100", "Invoice Date": "15/01/2026", "Amount": "$1,200.50", "Curr": " aed ", "Payment Date": "", "Invoice Status": "PAID", "Legacy Batch": "B-1"},
            {"Supplier": "Northwind", "Invoice #": "INV-101", "Invoice Date": "2026-02-01", "Amount": "100", "Curr": "USD", "Payment Date": "2026-02-05", "Invoice Status": "open", "Legacy Batch": "B-1"},
            {"Supplier": "Blank Key Co", "Invoice #": "", "Invoice Date": "2026-01-03", "Amount": "50", "Curr": "USD", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-2"},
            {"Supplier": "Blank Key Co", "Invoice #": "   ", "Invoice Date": "2026-01-04", "Amount": "60", "Curr": "USD", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-2"},
            {"Supplier": "Dup Co", "Invoice #": "INV-104", "Invoice Date": "2026-02-01", "Amount": "10", "Curr": "USD", "Payment Date": "", "Invoice Status": "void", "Legacy Batch": "B-3"},
            {"Supplier": "Dup Co", "Invoice #": "INV-104", "Invoice Date": "2026-02-02", "Amount": "11", "Curr": "USD", "Payment Date": "", "Invoice Status": "void", "Legacy Batch": "B-3"},
            {"Supplier": "Bad Date Co", "Invoice #": "INV-106", "Invoice Date": "not-a-date", "Amount": "10", "Curr": "USD", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-4"},
            {"Supplier": "Credit Co", "Invoice #": "INV-107", "Invoice Date": "13.03.2026", "Amount": "(100)", "Curr": "EUR", "Payment Date": "", "Invoice Status": "paid", "Legacy Batch": "B-4"},
            {"Supplier": "Cancelled Co", "Invoice #": "INV-108", "Invoice Date": "2026/03/04", "Amount": "€ 75.00", "Curr": "EUR", "Payment Date": "15/03/2026", "Invoice Status": "cancelled", "Legacy Batch": "B-5"},
            {"Supplier": "Bad Amount Co", "Invoice #": "INV-109", "Invoice Date": "2026-03-05", "Amount": "n/a", "Curr": "USD", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-5"},
            {"Supplier": "Gulf Spares", "Invoice #": "INV-110", "Invoice Date": "13-03-2026", "Amount": "2,500.00", "Curr": "AED", "Payment Date": "", "Invoice Status": "OPEN", "Legacy Batch": ""},
            {"Supplier": "Ambiguous Co", "Invoice #": "INV-111", "Invoice Date": "02/03/2026", "Amount": "1,200", "Curr": "AED", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-6"},
            {"Supplier": "Gulf Spares", "Invoice #": "inv-110", "Invoice Date": "2026-03-02", "Amount": "10", "Curr": "AED", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-6"},
            {"Supplier": "NULL", "Invoice #": "INV-112", "Invoice Date": "2026-04-01 09:30", "Amount": "1.200,50", "Curr": "EUR", "Payment Date": "N/A", "Invoice Status": "#N/A", "Legacy Batch": "B-6"},
            {"Supplier": "Science Co", "Invoice #": "INV-113", "Invoice Date": "15/01/2026", "Amount": "1e3", "Curr": "USD", "Payment Date": "", "Invoice Status": "None", "Legacy Batch": "B-7"},
            {"Supplier": "Serial Co", "Invoice #": "INV-114", "Invoice Date": "45321", "Amount": "1 200 AED", "Curr": "AED", "Payment Date": "", "Invoice Status": "open", "Legacy Batch": "B-7"},
            {"Supplier": "Amina  Noor", "Invoice #": "INV-115", "Invoice Date": "15-Mar-2026", "Amount": "1200-", "Curr": "AED", "Payment Date": "", "Invoice Status": "paid", "Legacy Batch": "B-8"},
        ]
    )


def _orders() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Order Ref": "SO-1", "Ordered": "15/03/2026", "Product Name": " Widget ", "Qty": "1,000.00", "Unit Price": "€ 2.50", "Sales Region": "u.a.e.", "Order Status": "shipped", "Channel": "web"},
            {"Order Ref": "SO-1", "Ordered": "2026-03-02", "Product Name": "Widget", "Qty": "2", "Unit Price": "2.50", "Sales Region": "UK", "Order Status": "shipped", "Channel": "web"},
            {"Order Ref": "", "Ordered": "2026-03-03", "Product Name": "Bolt", "Qty": "4", "Unit Price": "1", "Sales Region": "ksa", "Order Status": "open", "Channel": "counter"},
            {"Order Ref": "SO-4", "Ordered": "32/13/2026", "Product Name": "Cable", "Qty": "1", "Unit Price": "8", "Sales Region": "saudi", "Order Status": "open", "Channel": "counter"},
            {"Order Ref": "SO-7", "Ordered": "02/03/2026", "Product Name": "Cable", "Qty": "1", "Unit Price": "8", "Sales Region": "UAE", "Order Status": "open", "Channel": "counter"},
            {"Order Ref": "SO-8", "Ordered": "2026-04-01", "Product Name": "Cable", "Qty": "1,000", "Unit Price": "8", "Sales Region": "UAE", "Order Status": "open", "Channel": "counter"},
            {"Order Ref": "SO-5", "Ordered": "2026-03-06", "Product Name": "Gasket", "Qty": "ten", "Unit Price": "3", "Sales Region": "UAE", "Order Status": "canceled", "Channel": "web"},
            {"Order Ref": "SO-6", "Ordered": "15-Mar-2026", "Product Name": "Pump", "Qty": "(5)", "Unit Price": "$ 40", "Sales Region": " uk ", "Order Status": "", "Channel": "phone"},
        ]
    )


def _headcount() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {"Employee No": "E1", "Employee": " Amina Noor ", "Dept": "Fin", "Hire": "2024-11-01", "Employment Status": "A", "Termination": "", "Cost Center": "CC-100"},
            {"Employee No": "E2", "Employee": "Ravi Shah", "Dept": "Human Resources", "Hire": "13.12.2024", "Employment Status": "Terminated", "Termination": "15/01/2026", "Cost Center": "CC-200"},
            {"Employee No": "E2", "Employee": "Ravi Shah", "Dept": "HR", "Hire": "2024-12-01", "Employment Status": "Inactive", "Termination": "2026-01-15", "Cost Center": "CC-200"},
            {"Employee No": "", "Employee": "No Id", "Dept": "IT", "Hire": "2025-01-01", "Employment Status": "Active", "Termination": "", "Cost Center": "CC-400"},
            {"Employee No": "E5", "Employee": "Lina Haddad", "Dept": "sales", "Hire": "not-a-date", "Employment Status": "active", "Termination": "", "Cost Center": "CC-300"},
            {"Employee No": "E6", "Employee": "Omar Farouk", "Dept": "Finance", "Hire": "2023/06/01", "Employment Status": "inactive", "Termination": "", "Cost Center": "CC-100"},
            {"Employee No": "E7", "Employee": "Sara Quinn", "Dept": "  IT ", "Hire": "01-07-2022", "Employment Status": "ACTIVE", "Termination": "soon", "Cost Center": "CC-400"},
        ]
    )


if __name__ == "__main__":
    written = build_dirty_dataset()
    print(f"Wrote dirty CSVs to {written}")
