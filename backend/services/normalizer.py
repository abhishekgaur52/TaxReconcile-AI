import pandas as pd


REQUIRED_COLUMNS = [
    "name",
    "date",
    "amount",
    "type"
]

# Optional columns kept when present (used for TDS and schedule checks)
OPTIONAL_COLUMNS = [
    "tds",
    "category"
]


def normalize_dataframe(df):

    # Clean column names
    df.columns = [
        str(column).strip().lower()
        for column in df.columns
    ]

    # Check required columns
    missing_columns = [
        column
        for column in REQUIRED_COLUMNS
        if column not in df.columns
    ]

    if missing_columns:
        return {
            "status": "error",
            "message": "Missing required columns",
            "missing_columns": missing_columns,
            "available_columns": list(df.columns)
        }

    # Select required columns (+ optional ones when present)
    optional_present = [
        column for column in OPTIONAL_COLUMNS
        if column in df.columns
    ]

    df = df[REQUIRED_COLUMNS + optional_present].copy()

    # Clean name
    df["name"] = (
        df["name"]
        .astype(str)
        .str.strip()
        .str.upper()
    )

    # Treat empty / "nan" names as missing
    df.loc[df["name"].isin(["", "NAN", "NONE"]), "name"] = pd.NA

    # Convert date (each value parsed on its own so mixed formats survive)
    try:
        df["date"] = pd.to_datetime(
            df["date"],
            errors="coerce",
            format="mixed"
        )
    except (TypeError, ValueError):
        df["date"] = pd.to_datetime(
            df["date"],
            errors="coerce"
        )

    # Convert amount
    df["amount"] = (
        df["amount"]
        .astype(str)
        .str.replace("₹", "", regex=False)
        .str.replace(",", "", regex=False)
    )

    df["amount"] = pd.to_numeric(
        df["amount"],
        errors="coerce"
    )

    # Clean optional columns
    if "tds" in df.columns:
        df["tds"] = pd.to_numeric(
            df["tds"]
            .astype(str)
            .str.replace("₹", "", regex=False)
            .str.replace(",", "", regex=False),
            errors="coerce"
        ).fillna(0.0)

    if "category" in df.columns:
        df["category"] = (
            df["category"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.lower()
        )

    # Clean transaction type
    df["type"] = (
        df["type"]
        .astype(str)
        .str.strip()
        .str.lower()
    )

    # Remove invalid rows
    df = df.dropna(
        subset=["name", "date", "amount"]
    )

    return {
        "status": "success",
        "data": df
    }