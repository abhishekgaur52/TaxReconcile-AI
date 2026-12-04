"""
Ingestion layer (Checkpoint 1).

Reads CSV / Excel / JSON / PDF and returns a DataFrame using the standard
column names the rest of the pipeline expects:
    name, date, amount, type   (+ optional: tds, category)

Real AIS/TIS exports use different headers ("Information Source",
"Amount Paid/Credited", ...), so columns are mapped through an alias table.
"""
import json
import os
import re

import pandas as pd

COLUMN_ALIASES = {
    "name": [
        "name", "party", "party name", "source", "source name", "information source",
        "deductor", "deductor name", "deductor/collector name", "deductor collector name",
        "payer", "description", "narration", "security name", "scrip", "asset",
        "counterparty", "entity", "particulars",
    ],
    "date": [
        "date", "transaction date", "txn date", "value date", "date of transaction",
        "trade date", "sale date", "date of sale", "payment date", "posting date",
        "date of credit", "date of payment/credit", "date of payment credit",
    ],
    "amount": [
        "amount", "amount paid/credited", "amount paid credited", "gross amount",
        "value", "transaction amount", "amount (rs)", "amount (₹)", "amount(rs)",
        "credit", "sale value", "sale consideration", "proceeds", "income",
        "reported amount", "amount reported",
    ],
    "type": [
        "type", "transaction type", "nature", "income type", "information description",
        "transaction nature", "section", "head", "information code", "info code",
    ],
    "tds": [
        "tds", "tds amount", "tax deducted", "tax deducted at source", "tds deducted",
        "tax deducted (tds)", "tds/tcs", "tcs", "withholding", "withholding tax",
        "tax withheld", "tds credit",
    ],
    "category": [
        "category", "asset class", "income category", "asset category",
        "information category",
    ],
}

TARGET_ORDER = ["name", "date", "amount", "type", "tds", "category"]

FALLBACK_KEYWORDS = {
    "name": ["name", "party", "deductor", "source"],
    "date": ["date"],
    "amount": ["amount", "value"],
    "type": ["type", "nature"],
    "tds": ["tds", "tax deducted", "withh"],
}


def _clean_header(value):
    text = re.sub(r"[_\-]", " ", str(value))
    return re.sub(r"\s+", " ", text).strip().lower()


_ALIASES = {
    target: {_clean_header(a) for a in aliases}
    for target, aliases in COLUMN_ALIASES.items()
}
_ALL_ALIASES = set().union(*_ALIASES.values())


# ------------------------------------------------------------------
# readers
# ------------------------------------------------------------------
def _read_csv_raw(path):
    for encoding in ("utf-8-sig", "latin-1"):
        try:
            return pd.read_csv(
                path, header=None, dtype=str, encoding=encoding,
                engine="python", on_bad_lines="skip", skip_blank_lines=True,
            )
        except UnicodeDecodeError:
            continue
    raise ValueError("Could not decode CSV file")


def _flatten(record):
    flat = {}
    for key, value in record.items():
        if isinstance(value, dict):
            for key2, value2 in value.items():
                flat[f"{key}_{key2}"] = value2
        else:
            flat[key] = value
    return flat


def _collect_record_lists(node, parent_key="", found=None):
    """Find every list-of-dicts anywhere in a JSON document."""
    if found is None:
        found = []
    if isinstance(node, list):
        if node and all(isinstance(x, dict) for x in node):
            found.append((parent_key, node))
        else:
            for item in node:
                _collect_record_lists(item, parent_key, found)
    elif isinstance(node, dict):
        for key, value in node.items():
            _collect_record_lists(value, str(key), found)
    return found


def _json_to_frame(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        data = json.load(handle)

    groups = _collect_record_lists(data)
    if not groups:
        raise ValueError("JSON does not contain a list of transaction records")

    records = []
    for key, items in groups:
        for item in items:
            record = _flatten(item)
            has_type = any(
                _clean_header(k) in (_ALIASES["type"] | _ALIASES["category"])
                for k in record
            )
            if not has_type and key:
                record["category"] = re.sub(r"[_\-]+", " ", key).strip()  # section name, e.g. "sale of shares"
            records.append(record)
    return pd.DataFrame(records)


_PDF_LINE = re.compile(
    r"^(?P<name>.+?)\s+"
    r"(?P<date>\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4})\s+"
    r"(?P<amount>(?:₹|Rs\.?|INR)?\s*-?[\d,]+(?:\.\d+)?)\s+"
    r"(?P<type>[A-Za-z][A-Za-z /&-]*?)"
    r"(?:\s+(?P<tds>[\d,]+(?:\.\d+)?))?\s*$"
)


def _pdf_to_frame(path):
    try:
        import pymupdf as fitz
    except ImportError:  # older installs
        import fitz

    document = fitz.open(path)

    # 1) real tables
    table_rows = []
    for page in document:
        try:
            for table in page.find_tables().tables:
                table_rows.extend(table.extract())
        except Exception:
            pass
    if len(table_rows) >= 2:
        raw = pd.DataFrame(table_rows)
        header_idx, hits = _best_header_row(raw)
        if hits >= 3:
            return raw, True

    # 2) text lines
    records = []
    for page in document:
        for line in page.get_text().splitlines():
            match = _PDF_LINE.match(line.strip())
            if match:
                records.append({k: v for k, v in match.groupdict().items() if v is not None})
    if not records:
        raise ValueError(
            "No tabular transactions could be extracted from the PDF "
            "(scanned/image PDFs need OCR, which is not included)"
        )
    return pd.DataFrame(records), False


# ------------------------------------------------------------------
# header + column mapping
# ------------------------------------------------------------------
def _best_header_row(raw):
    best_row, best_hits = 0, -1
    for i in range(min(15, len(raw))):
        hits = sum(1 for v in raw.iloc[i] if _clean_header(v) in _ALL_ALIASES)
        if hits > best_hits:
            best_row, best_hits = i, hits
    return best_row, best_hits


def _apply_header(raw):
    header_idx, hits = _best_header_row(raw)
    if hits < 2:
        header_idx = 0
    names, seen = [], {}
    for i, value in enumerate(raw.iloc[header_idx]):
        name = str(value).strip() if pd.notna(value) and str(value).strip() else f"column_{i}"
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else f"{name}_{seen[name]}")
    df = raw.iloc[header_idx + 1:].reset_index(drop=True)
    df.columns = names
    return df


def _map_columns(df):
    cleaned = {col: _clean_header(col) for col in df.columns}
    mapping, used = {}, set()

    for target in TARGET_ORDER:
        for col, clean in cleaned.items():
            if col not in used and clean in _ALIASES[target]:
                mapping[target] = col
                used.add(col)
                break

    for target, keywords in FALLBACK_KEYWORDS.items():
        if target in mapping:
            continue
        for col, clean in cleaned.items():
            if col not in used and any(k in clean for k in keywords):
                mapping[target] = col
                used.add(col)
                break
    return mapping


def _clean_number(value):
    if value is None or (isinstance(value, float) and value != value):
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if text.lower() in ("", "nan", "none", "-", "nil"):
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = re.sub(r"(?i)rs\.?|inr|₹|[,\s()]", "", text)
    text = re.sub(r"(?i)(cr|dr)$", "", text)
    try:
        number = float(text)
    except ValueError:
        return None
    return -number if negative else number


def _fix_dates(series):
    """Indian files are DD-MM-YYYY; pandas would otherwise guess month-first."""
    if pd.api.types.is_object_dtype(series) or pd.api.types.is_string_dtype(series):
        sample = series.dropna().astype(str).head(50)
        if len(sample) and sample.str.match(r"^\s*\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b").mean() >= 0.6:
            try:
                return pd.to_datetime(series, dayfirst=True, errors="coerce", format="mixed")
            except (TypeError, ValueError):
                return pd.to_datetime(series, dayfirst=True, errors="coerce")
    return series


# ------------------------------------------------------------------
# public API
# ------------------------------------------------------------------
def load_file(path):
    """Returns {"df": DataFrame, "info": {...}, "warnings": [...]}"""
    extension = os.path.splitext(path)[1].lower()
    warnings = []

    if extension == ".csv":
        raw, headerless, fmt = _read_csv_raw(path), True, "CSV"
    elif extension in (".xlsx", ".xls"):
        raw = pd.read_excel(path, header=None, sheet_name=0)
        headerless, fmt = True, "Excel"
    elif extension == ".json":
        raw, headerless, fmt = _json_to_frame(path), False, "JSON"
    elif extension == ".pdf":
        raw, headerless = _pdf_to_frame(path)
        fmt = "PDF"
    else:
        raise ValueError("Unsupported file format. Use .csv, .xlsx, .xls, .json or .pdf")

    raw = raw.dropna(how="all")
    if raw.empty:
        raise ValueError("The file contains no data")

    df = _apply_header(raw) if headerless else raw.reset_index(drop=True)
    df = df.dropna(how="all").reset_index(drop=True)
    original_columns = [str(c) for c in df.columns]

    mapping = _map_columns(df)
    out = pd.DataFrame({target: df[col] for target, col in mapping.items()})

    if "type" not in out.columns:
        if "category" in out.columns:
            out["type"] = out["category"]
        elif {"name", "date", "amount"} <= set(out.columns):
            out["type"] = "unknown"
            warnings.append("No transaction type column found; using 'unknown' for matching.")

    if "amount" in out.columns:
        out["amount"] = out["amount"].map(_clean_number)
    if "tds" in out.columns:
        out["tds"] = out["tds"].map(_clean_number)
    if "date" in out.columns:
        out["date"] = _fix_dates(out["date"])

    info = {
        "format": fmt,
        "rows_read": int(len(out)),
        "mapping": {k: str(v) for k, v in mapping.items()},
        "original_columns": original_columns,
    }
    return {"df": out, "info": info, "warnings": warnings}
