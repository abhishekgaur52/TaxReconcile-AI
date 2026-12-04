import io
import json
import os
import warnings

import pandas as pd
import pytest
from fastapi.testclient import TestClient

warnings.filterwarnings("ignore")

from services import model_registry
from main import app
from services.ingestion import load_file

client = TestClient(app)
SAMPLES = os.path.join(os.path.dirname(__file__), "..", "sample_data")


def sample(name):
    return os.path.join(SAMPLES, name)


def post(gov, usr="user_broker_sample.csv"):
    with open(sample(gov), "rb") as g, open(sample(usr), "rb") as u:
        return client.post(
            "/reconcile",
            files={"government_file": (gov, g), "user_file": (usr, u)},
        )


def types(report):
    return {f["type"] for f in report["tax_findings"]}


# ---------------- basics ----------------
def test_health():
    assert client.get("/health").json()["status"] == "healthy"


def test_original_simple_samples_still_work():
    r = post("government_sample.csv", "user_sample.csv")
    assert r.status_code == 200
    s = r.json()["summary"]
    assert s["government_records"] == 7 and s["matched"] >= 1
    assert client.get("/download-corrections").content[:2] == b"PK"


def test_missing_columns_gives_clear_error():
    bad = {"government_file": ("a.csv", b"x,y\n1,2\n"), "user_file": ("b.csv", b"x,y\n1,2\n")}
    r = client.post("/reconcile", files=bad)
    assert r.status_code == 400
    assert "Missing required columns" in r.json()["message"]
    assert "Columns found in the file" in r.json()["message"]


# ---------------- checkpoint 1: ingestion ----------------
def test_alias_mapping_and_indian_dates():
    info = load_file(sample("government_ais_sample.csv"))
    assert info["info"]["mapping"]["name"] == "Information Source"
    assert info["info"]["mapping"]["tds"] == "TDS Deducted"
    # 01-04-2024 must be 1 April, not 4 January
    assert str(info["df"]["date"].iloc[0])[:10] == "2024-04-01"


def test_csv_json_pdf_give_identical_results():
    base = post("government_ais_sample.csv").json()["summary"]
    for other in ("government_ais_sample.json", "government_ais_sample.pdf"):
        s = post(other).json()["summary"]
        for key in ("government_records", "matched", "mismatched",
                    "missing_in_user", "tds_mismatches", "date_mismatches"):
            assert s[key] == base[key], (other, key)


def test_excel_input_and_header_preamble(tmp_path):
    # junk lines above the real header, as in real AIS exports
    path = tmp_path / "gov.xlsx"
    rows = [["AIS Report", None, None, None], ["FY 2024-25", None, None, None],
            ["Name", "Date", "Amount", "Type"],
            ["Infosys Ltd", "2024-04-01", 100000, "Salary"],
            ["TCS", "2024-05-01", 50000, "Interest"]]
    pd.DataFrame(rows).to_excel(path, header=False, index=False)
    loaded = load_file(str(path))
    assert len(loaded["df"]) == 2 and "amount" in loaded["df"].columns


def test_pdf_without_transactions_is_rejected_clearly(tmp_path):
    import pymupdf
    doc = pymupdf.open(); doc.new_page().insert_text((40, 60), "nothing useful"); 
    p = tmp_path / "x.pdf"; doc.save(str(p))
    with pytest.raises(ValueError, match="No tabular transactions"):
        load_file(str(p))


# ---------------- checkpoints 2 & 3: matching + findings ----------------
def test_findings_detected():
    r = post("government_ais_sample.csv").json()
    assert {
        "MISSING_TDS_CREDIT", "MISMATCHED_SALE_DATE", "AMOUNT_VARIANCE",
        "DUPLICATE_GOVERNMENT_ENTRY", "UNREPORTED_INCOME",
        "DOUBLE_COUNTED_INCOME", "NOT_IN_GOVERNMENT_RECORDS",
    } <= types(r)
    assert r["summary"]["tds_issues"] == 1
    assert r["summary"]["double_counted_income"] == 1


def test_split_trades_aggregate_into_one_match():
    r = post("government_ais_sample.csv").json()
    zerodha = [x for x in r["reconciliation_results"]
               if x.get("government_name") == "ZERODHA BROKING"][0]
    assert zerodha["status"] == "MATCH"
    assert "AGGREGATED" in zerodha["match_note"]
    assert zerodha["user_amount"] == 50000


def test_two_day_sale_date_is_matched_but_flagged():
    r = post("government_ais_sample.csv").json()
    row = [x for x in r["reconciliation_results"]
           if x.get("government_name") == "RELIANCE INDUSTRIES"][0]
    assert row["status"] == "DATE_MISMATCH" and row["date_difference_days"] == 2


def test_rupee_tolerance_on_amounts():
    gov = b"name,date,amount,type\nAcme,2024-01-01,1000.50,interest\n"
    usr = b"name,date,amount,type\nAcme,2024-01-01,1000.00,interest\n"
    r = client.post("/reconcile", files={"government_file": ("g.csv", gov), "user_file": ("u.csv", usr)})
    assert r.json()["summary"]["matched"] == 1


# ---------------- checkpoint 4: dispute file ----------------
def test_dispute_schema():
    post("government_ais_sample.csv")
    doc = client.get("/download-dispute?format=json").json()
    assert doc["schema_version"] == "1.0"
    cats = {d["category"] for d in doc["disputes"]}
    assert {"DUPLICATE_ENTRY", "INCORRECT_DATE", "INCORRECT_AMOUNT"} <= cats
    for d in doc["disputes"]:
        assert d["requested_action"] and d["evidence_required"] and d["reason"]
    acts = {a["category"] for a in doc["taxpayer_actions"]}
    assert {"CLAIM_TDS_CREDIT", "REMOVE_DUPLICATE_FROM_RETURN",
            "VERIFY_AND_DECLARE_OR_DISPUTE", "REPORT_HIGHER_AMOUNT"} <= acts
    xl = pd.ExcelFile(io.BytesIO(client.get("/download-dispute?format=xlsx").content))
    assert xl.sheet_names == ["Disputes", "Taxpayer Actions"]


# ---------------- checkpoint 5: reconciled dataset ----------------
def test_reconciled_dataset_rules():
    r = post("government_ais_sample.csv").json()
    ds = r["reconciled_dataset"]
    by = {}
    for row in ds["rows"]:
        by.setdefault(row["name"], []).append(row)
    assert {x["amount_basis"] for x in by["ITC LTD"]} == {"AGREED", "EXCLUDED_DUPLICATE"}
    assert by["WIPRO LTD"][0]["reconciled_amount"] == 12000  # higher of 12000 / 10000
    assert by["INFOSYS LTD"][0]["filing_ready"] is True
    assert by["RELIANCE INDUSTRIES"][0]["schedule_hint"].startswith("Schedule CG")
    assert ds["summary"]["total_reconciled_income"] == 1168999
    assert ds["summary"]["total_tds_credit"] == 11500
    assert ds["summary"]["ready_to_file"] is False
    assert ds["summary"]["discrepancy_alert_risk"] == "HIGH"
    xl = pd.ExcelFile(io.BytesIO(client.get("/download-reconciled").content))
    assert "Reconciled Dataset" in xl.sheet_names and "Validation Summary" in xl.sheet_names


def test_clean_files_are_filing_ready():
    data = b"name,date,amount,type\nInfosys,2024-04-01,100000,salary\nTCS,2024-05-01,50000,interest\n"
    r = client.post("/reconcile", files={"government_file": ("g.csv", data), "user_file": ("u.csv", data)}).json()
    assert r["summary"]["ready_to_file"] is True
    assert r["summary"]["discrepancy_alert_risk"] == "NONE"


# ---------------- MLOps ----------------
def test_models_and_metrics_endpoints():
    post("government_ais_sample.csv")
    models = client.get("/models").json()
    assert models["count"] >= 1 and models["latest"]["algorithm"] == "IsolationForest"
    assert os.path.exists(os.path.join(model_registry.MODEL_DIR, models["latest"]["model_file"]))
    metrics = client.get("/metrics").json()
    assert metrics["runs"] >= 1 and metrics["average_total_seconds"] is not None


def test_report_includes_timing():
    r = post("government_ais_sample.csv").json()
    assert r["summary"]["processing_time_seconds"] >= 0
    assert {"ingest_seconds", "reconcile_seconds", "total_seconds"} <= set(r["timings"])
