# Data Prep

A local page that maps one CSV onto a declared data type and writes an analysis-ready table, a change log, and a quarantine file.

The cleaner does not guess. A date or amount with two valid readings is quarantined. A year outside 1900–2100 is quarantined. A blank required value, a key made only of punctuation, an unknown category, a repeated key, and a date that falls before an earlier date in the same row are quarantined with a reason. Amounts are read as exact decimals.

## Data types

| Type | Key | What a new file needs |
| --- | --- | --- |
| Vendor payments | `invoice_number` | Map supplier, invoice, invoice date, amount, and currency |
| Sales orders | `order_id` | Map order, date, product, quantity, price, and region |
| HR headcount | `employee_id` | Map employee, name, department, hire date, and status |

Each type is one JSON file in `types/`. A new file is a new type. It can use text, date, amount, and category labels, and it can declare a `date_order` check.

## Quick start

### Docker

- Windows: `./start.ps1`
- macOS / Linux: `chmod +x start.sh && ./start.sh`

The page is at http://localhost:8000.

### Local Python

```bash
pip install -r requirements.txt
uvicorn api:app --host 0.0.0.0 --port 8000
```

### Checks

```bash
python generate_dirty_data.py
python test_hypotheses.py
python benchmark.py
```

`dirty_data/` holds the sample files. Their headers are not the catalog labels, so the page has to map them.

## What the download contains

- `clean.csv` keeps the rows that passed. Dates are `YYYY-MM-DD`. Amounts are plain numbers.
- `prep_log.csv` records each cell that changed.
- `quarantine.csv` records the source line, the label, the raw value, and the reason.

A cell that Excel would execute (`=`, `+`, `@`, or a leading `-` that is not a number) is prefixed with a quote in the download. A real negative amount is left as a number.

Uploaded files stay in `output/runs/` and old runs are pruned. That folder is not part of the repository.

## Author

**Majid Mumtaz** — CIA, ACA (ICAEW), FCCA, GRCP, GRCA, COSO ERM  
Director of Internal Audit & Risk Advisory | Author of *The Audit Signal*

## License

MIT License — Copyright (c) 2026 Majid Mumtaz. See [LICENSE](LICENSE).
