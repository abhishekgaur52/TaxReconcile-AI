"""
Lightweight model registry + run log (MLOps).

* every trained IsolationForest is saved as a versioned .joblib with metadata
* `latest.json` points at the newest version, old versions are pruned
* every reconciliation run is appended to logs/runs.jsonl (latency, counts)
"""
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone

import joblib

# Kept outside the project folder so file watchers (Live Server / --reload)
# do not react to runtime writes. Same env var as main.py.
DATA_DIR = os.environ.get("TAXRECONCILE_DATA_DIR") or os.path.join(
    tempfile.gettempdir(), "TaxReconcile-AI"
)
MODEL_DIR = os.path.join(DATA_DIR, "models")
LOG_DIR = os.path.join(DATA_DIR, "logs")
RUN_LOG = os.path.join(LOG_DIR, "runs.jsonl")
MAX_VERSIONS = 20


def save_model(model, metadata):
    os.makedirs(MODEL_DIR, exist_ok=True)

    now = datetime.now(timezone.utc)
    digest = hashlib.sha1(
        json.dumps(metadata, sort_keys=True, default=str).encode()
    ).hexdigest()[:8]
    version = f"{now.strftime('%Y%m%dT%H%M%S%f')}-{digest}"

    model_path = os.path.join(MODEL_DIR, f"isolation_forest_{version}.joblib")
    joblib.dump(model, model_path)

    record = {
        "version": version,
        "created_at": now.isoformat(),
        "model_file": os.path.basename(model_path),
        **metadata,
    }

    with open(os.path.join(MODEL_DIR, f"isolation_forest_{version}.json"), "w") as f:
        json.dump(record, f, indent=2, default=str)
    with open(os.path.join(MODEL_DIR, "latest.json"), "w") as f:
        json.dump(record, f, indent=2, default=str)

    _prune()
    return record


def _prune():
    versions = sorted(
        name for name in os.listdir(MODEL_DIR)
        if name.startswith("isolation_forest_") and name.endswith(".json")
    )
    for old in versions[:-MAX_VERSIONS]:
        base = old[:-5]
        for ext in (".json", ".joblib"):
            try:
                os.remove(os.path.join(MODEL_DIR, base + ext))
            except OSError:
                pass


def list_models(limit=20):
    if not os.path.isdir(MODEL_DIR):
        return []
    records = []
    for name in sorted(os.listdir(MODEL_DIR), reverse=True):
        if name.startswith("isolation_forest_") and name.endswith(".json"):
            try:
                with open(os.path.join(MODEL_DIR, name)) as f:
                    records.append(json.load(f))
            except (OSError, ValueError):
                continue
        if len(records) >= limit:
            break
    return records


def log_run(record):
    os.makedirs(LOG_DIR, exist_ok=True)
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), **record}
    with open(RUN_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, default=str) + "\n")


def read_runs(limit=50):
    if not os.path.exists(RUN_LOG):
        return []
    with open(RUN_LOG, encoding="utf-8") as f:
        lines = f.readlines()[-limit:]
    runs = []
    for line in lines:
        try:
            runs.append(json.loads(line))
        except ValueError:
            continue
    return runs
