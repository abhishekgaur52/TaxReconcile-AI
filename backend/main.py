import math
import os
import tempfile
import time
import uuid

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from services import model_registry
from services.anomaly_detector import detect_record_anomalies
from services.correction_file_generator import generate_correction_file
from services.correction_generator import generate_corrections
from services.dispute_generator import build_dispute_file, export_dispute_files
from services.final_dataset import build_reconciled_dataset, export_reconciled_dataset
from services.ingestion import load_file
from services.ml_anomaly_detector import detect_ml_anomalies
from services.normalizer import normalize_dataframe
from services.reconciler import calculate_score, find_duplicates, reconcile_data
from services.report_generator import generate_report
from services.tax_checks import detect_tax_findings, summarize_findings

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Runtime files (uploads, generated reports) are kept OUTSIDE the project folder.
# If they were written inside the project, editors such as VS Code "Live Server"
# or `uvicorn --reload` would see the new files, restart/reload, and the page
# would refresh and lose the results. Override with env var TAXRECONCILE_DATA_DIR.
DATA_DIR = os.environ.get("TAXRECONCILE_DATA_DIR") or os.path.join(
    tempfile.gettempdir(), "TaxReconcile-AI"
)
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
CORRECTION_FILE = os.path.join(UPLOAD_DIR, "tax_corrections.xlsx")
DISPUTE_JSON = os.path.join(UPLOAD_DIR, "dispute_feedback.json")
DISPUTE_XLSX = os.path.join(UPLOAD_DIR, "dispute_feedback.xlsx")
RECONCILED_FILE = os.path.join(UPLOAD_DIR, "reconciled_dataset.xlsx")
OUTPUT_FILES = [CORRECTION_FILE, DISPUTE_JSON, DISPUTE_XLSX, RECONCILED_FILE]
os.makedirs(UPLOAD_DIR, exist_ok=True)

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

app = FastAPI(title="TaxReconcile-AI")

# Local development: any origin (including file:// -> "null"). No credentials are used.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------
def clean_json(value):
    """Make pandas/numpy values JSON-safe (NaN/inf -> None, numpy -> python)."""
    if isinstance(value, dict):
        return {k: clean_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean_json(v) for v in value]
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except Exception:
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, pd.Timestamp):
        return str(value)
    return value


def fail(message, status_code=400, **extra):
    return JSONResponse(
        status_code=status_code,
        content={"status": "error", "message": message, **extra},
    )


async def save_upload(upload: UploadFile) -> str:
    name = os.path.basename(upload.filename or "upload")
    path = os.path.join(UPLOAD_DIR, f"{uuid.uuid4().hex}_{name}")
    with open(path, "wb") as f:
        f.write(await upload.read())
    return path


def remove_quietly(path):
    try:
        os.remove(path)
    except OSError:
        pass


# ------------------------------------------------------------------
# endpoints
# ------------------------------------------------------------------
@app.get("/")
def home():
    return {"message": "TaxReconcile-AI backend is running"}


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.post("/reconcile")
async def reconcile(
    government_file: UploadFile = File(...),
    user_file: UploadFile = File(...),
):
    saved = []
    started = time.perf_counter()
    timings = {}

    try:
        warnings, ingestion, frames = [], {}, {}

        # ---------------- ingest + normalize ----------------
        step = time.perf_counter()

        for label, upload in (("government", government_file), ("user", user_file)):
            path = await save_upload(upload)
            saved.append(path)

            try:
                loaded = load_file(path)
            except Exception as exc:
                return fail(f"Could not read {label} file: {exc}")

            warnings.extend(f"{label.capitalize()} file: {w}" for w in loaded["warnings"])

            norm = normalize_dataframe(loaded["df"])
            if norm["status"] != "success":
                return fail(
                    f"{label.capitalize()} file: {norm['message']}: "
                    f"{', '.join(norm.get('missing_columns', []))}. "
                    f"Columns found in the file: "
                    f"{', '.join(loaded['info']['original_columns'])}",
                    details=norm,
                )

            data = norm["data"].reset_index(drop=True)
            if data.empty:
                return fail(
                    f"{label.capitalize()} file has no valid rows "
                    "(check name, date and amount values)."
                )

            dropped = loaded["info"]["rows_read"] - len(data)
            if dropped > 0:
                warnings.append(
                    f"{label.capitalize()} file: {dropped} row(s) skipped "
                    "(missing or invalid name, date or amount)."
                )

            ingestion[label] = {**loaded["info"], "rows_valid": int(len(data))}
            frames[label] = data

        government_df, user_df = frames["government"], frames["user"]

        gov_tds = "tds" in government_df.columns
        usr_tds = "tds" in user_df.columns
        if gov_tds != usr_tds:
            warnings.append(
                "TDS column found only in the "
                f"{'government' if gov_tds else 'user'} file; TDS checks were skipped."
            )
        elif not gov_tds:
            warnings.append("No TDS column in either file; TDS checks were skipped.")

        timings["ingest_seconds"] = round(time.perf_counter() - step, 3)

        # ---------------- reconcile + analyse ----------------
        step = time.perf_counter()

        results = reconcile_data(government_df, user_df)
        timings["reconcile_seconds"] = round(time.perf_counter() - step, 3)

        step = time.perf_counter()

        government_duplicates = find_duplicates(government_df)
        user_duplicates = find_duplicates(user_df)
        anomalies = detect_record_anomalies(results)
        ml_anomalies = detect_ml_anomalies(user_df)
        corrections = generate_corrections(results, anomalies, ml_anomalies)
        tax_findings = detect_tax_findings(results)
        score = calculate_score(results)

        disputes = build_dispute_file(
            tax_findings,
            context={
                "government_file": government_file.filename,
                "user_file": user_file.filename,
            },
        )
        reconciled = build_reconciled_dataset(results, tax_findings)

        timings["analysis_seconds"] = round(time.perf_counter() - step, 3)

        # ---------------- output files ----------------
        step = time.perf_counter()

        for old in OUTPUT_FILES:  # never serve a stale file
            remove_quietly(old)

        file_info = generate_correction_file(corrections, CORRECTION_FILE)
        if not file_info.get("file"):
            pd.DataFrame(
                [{"Message": "No corrections required"}]
            ).to_excel(CORRECTION_FILE, index=False)

        export_dispute_files(disputes, DISPUTE_JSON, DISPUTE_XLSX)
        export_reconciled_dataset(reconciled, RECONCILED_FILE)

        timings["export_seconds"] = round(time.perf_counter() - step, 3)

        total = round(time.perf_counter() - started, 3)

        report = generate_report(
            government_df,
            user_df,
            results,
            government_duplicates,
            user_duplicates,
            anomalies,
            ml_anomalies,
            corrections,
            score,
            tax_findings=tax_findings,
            disputes=disputes,
            reconciled_dataset=reconciled,
            warnings=warnings,
            ingestion=ingestion,
            processing_time_seconds=total,
        )
        report["timings"] = {**timings, "total_seconds": total}

        try:
            model_registry.log_run({
                "government_records": len(government_df),
                "user_records": len(user_df),
                "score": score,
                "findings": summarize_findings(tax_findings),
                "ml_anomalies": ml_anomalies.get("anomalies_detected", 0),
                "model_version": ml_anomalies.get("model_version"),
                "timings": report["timings"],
            })
        except Exception:
            pass  # logging must never break a run

        return JSONResponse(content=clean_json(report))

    except Exception as exc:  # surface the real reason to the frontend
        return fail(f"Server error during reconciliation: {exc}", status_code=500)
    finally:
        for p in saved:
            remove_quietly(p)


@app.post("/normalize")
async def normalize(file: UploadFile = File(...)):
    path = await save_upload(file)
    try:
        loaded = load_file(path)
        norm = normalize_dataframe(loaded["df"])
        if norm["status"] != "success":
            return fail(norm["message"], details=norm)
        df = norm["data"]
        df["date"] = df["date"].astype(str)
        return clean_json({
            "status": "success",
            "rows": len(df),
            "mapping": loaded["info"]["mapping"],
            "data": df.to_dict("records"),
        })
    except Exception as exc:
        return fail(str(exc))
    finally:
        remove_quietly(path)


@app.post("/upload")
async def upload(file: UploadFile = File(...)):
    path = await save_upload(file)
    try:
        from services.file_processor import process_file  # lazy: needs pymupdf

        return clean_json(process_file(path))
    except Exception as exc:
        return fail(str(exc))
    finally:
        remove_quietly(path)


def _download(path, filename, media_type, missing="No file yet. Run a reconciliation first."):
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=missing)
    return FileResponse(path, filename=filename, media_type=media_type)


@app.get("/download-corrections")
def download_corrections():
    return _download(CORRECTION_FILE, "tax_corrections.xlsx", XLSX_TYPE,
                     "No correction file yet. Run a reconciliation first.")


@app.get("/download-dispute")
def download_dispute(format: str = "json"):
    if format == "xlsx":
        return _download(DISPUTE_XLSX, "dispute_feedback.xlsx", XLSX_TYPE)
    return _download(DISPUTE_JSON, "dispute_feedback.json", "application/json")


@app.get("/download-reconciled")
def download_reconciled():
    return _download(RECONCILED_FILE, "reconciled_dataset.xlsx", XLSX_TYPE)


# ------------------------------------------------------------------
# MLOps
# ------------------------------------------------------------------
@app.get("/models")
def models(limit: int = 20):
    versions = model_registry.list_models(limit)
    return clean_json({"count": len(versions), "latest": versions[0] if versions else None,
                       "versions": versions})


@app.get("/metrics")
def metrics(limit: int = 50):
    runs = model_registry.read_runs(limit)
    totals = [r["timings"]["total_seconds"] for r in runs if r.get("timings")]
    return clean_json({
        "runs": len(runs),
        "average_total_seconds": round(sum(totals) / len(totals), 3) if totals else None,
        "max_total_seconds": max(totals) if totals else None,
        "history": runs,
    })
