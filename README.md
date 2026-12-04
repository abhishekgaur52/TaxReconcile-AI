# TaxReconcile-AI

Pre-filing reconciliation engine: compares government AIS/TIS records with a
taxpayer's own records (bank, broker, income statements), finds discrepancies,
generates dispute/feedback files and a validated reconciled dataset.

## What it does (project checkpoints)

| # | Objective | Where |
|---|-----------|-------|
| 1 | Ingest government (JSON/PDF/CSV/Excel) and user (CSV/Excel/PDF/JSON) files | `services/ingestion.py` |
| 2 | Fuzzy name + numeric alignment, tolerances, split-trade aggregation | `services/matcher.py`, `services/reconciler.py` |
| 3 | Variances, double-counted income, missing TDS credits, sale-date mismatches | `services/tax_checks.py` |
| 4 | Dispute / feedback schema (JSON + Excel) | `services/dispute_generator.py` |
| 5 | Reconciled, validated dataset with schedule hints and readiness | `services/final_dataset.py` |
| + | ML anomalies, model versioning, run metrics (MLOps) | `services/ml_anomaly_detector.py`, `services/model_registry.py` |

### Ingestion
* `.csv`, `.xlsx`, `.json`, `.pdf` (text-based PDFs; scanned PDFs need OCR, not included).
* Column names are mapped automatically ("Information Source", "Amount Paid/Credited",
  "TDS Deducted", ...). The mapping used is returned in the report under `ingestion`.
* Header rows below a preamble are detected; `DD-MM-YYYY` dates are read day-first.
* `.xls` (old Excel) needs `pip install xlrd`.
* Required fields: name, date, amount (type defaults to `unknown` if absent).
  Optional: `tds`, `category`.

### Matching
* Amount tolerance ₹1, date window ±2 days (flagged, never silently accepted),
  parties must have name similarity of at least 50.
* One government record = several user records (or the reverse) is matched by
  summing amounts on the same date/type/party.
* Statuses: `MATCH`, `MISMATCH`, `PARTIAL_MATCH`, `DATE_MISMATCH`, `TDS_MISMATCH`,
  `MISSING_IN_USER`, `MISSING_IN_GOVERNMENT`. Each row lists its `issues`.

### Findings
`AMOUNT_VARIANCE`, `MISMATCHED_SALE_DATE`, `DATE_MISMATCH`, `TYPE_MISMATCH`,
`NAME_MISMATCH`, `MISSING_TDS_CREDIT`, `EXCESS_TDS_CLAIM`, `DOUBLE_COUNTED_INCOME`,
`DUPLICATE_GOVERNMENT_ENTRY`, `UNREPORTED_INCOME`, `NOT_IN_GOVERNMENT_RECORDS`.

TDS checks run only when **both** files have a TDS column (otherwise a warning is returned).

### Dispute / feedback file
`disputes` (errors in government records, with requested action and evidence list),
`taxpayer_actions` (things you must fix or declare) and `informational`.
Category names are generic: map them to the exact options of the portal before submitting.

### Reconciled dataset
Policy (edit in `final_dataset.py`): agreed amount as is; if amounts differ the **higher** is
used; one-sided records keep their amount; double-counted lines are excluded.
Schedule mapping is indicative. The tool lowers the risk of discrepancy notices but cannot
guarantee none; have a professional review before filing.

## Project structure

```text
TaxReconcile-AI/
├── backend/
│   ├── main.py
│   ├── requirements.txt        # minimal dependencies
│   ├── requirements-full.txt   # your original full freeze
│   ├── test_api.py             # 16 tests
│   ├── benchmark.py            # speed check
│   ├── services/
├── frontend/
│   ├── index.html
│   ├── script.js
│   └── style.css
├── sample_data/
└── README.md
```

## Setup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Run

Easiest: double-click `run_backend.bat`, then `run_frontend.bat` (or `.sh` on Linux/Mac), open `http://127.0.0.1:5500`.

> **Page refreshes / results disappear?** That happens when the frontend is opened with VS Code
> *Live Server* (or the backend uses `--reload`) and the backend writes files inside the project folder.
> Fixed: generated files now go to your temp folder (`TaxReconcile-AI` inside it, override with
> `TAXRECONCILE_DATA_DIR`), `.vscode/settings.json` makes Live Server ignore backend files, and the
> run scripts start without `--reload`.

Manual commands:

```powershell
# terminal 1
cd backend
python -m uvicorn main:app --reload

# terminal 2
cd frontend
python -m http.server 5500
```

Open `http://127.0.0.1:5500`. API docs: `http://127.0.0.1:8000/docs`.

Try it with `sample_data/government_ais_sample.csv` (or the `.json` / `.pdf` twin)
and `sample_data/user_broker_sample.csv`.

## API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/`, `/health` | Status |
| POST | `/reconcile` | `government_file` + `user_file` -> full report |
| POST | `/normalize` | Normalize one file (returns column mapping) |
| POST | `/upload` | Inspect one file |
| GET | `/download-corrections` | `tax_corrections.xlsx` |
| GET | `/download-dispute?format=json\|xlsx` | Dispute / feedback file |
| GET | `/download-reconciled` | `reconciled_dataset.xlsx` |
| GET | `/models` | Saved ML model versions |
| GET | `/metrics` | Run history and latency |

## Tests and benchmark

```powershell
cd backend
python -m pytest
python benchmark.py 1000 5000
```

Measured on the sandbox used for development (reconcile + analysis):
1,000 rows ≈ 0.1 s, 3,000 rows ≈ 0.7 s, 5,000 rows ≈ 1.6 s. Your hardware will differ.

## Notes
* Every run deletes the previous output files, so a stale file is never served.
* CORS is open for local development only.
* Anomaly detection retrains per upload (unsupervised); each trained model is versioned
  in `<temp>/TaxReconcile-AI/models/` and each run is logged to `<temp>/TaxReconcile-AI/logs/runs.jsonl`.
