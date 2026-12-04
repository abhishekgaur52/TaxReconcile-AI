import pandas as pd

from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import LabelEncoder


def detect_ml_anomalies(
    df,
    contamination=0.10
):

    # ======================================
    # CHECK MINIMUM DATA
    # ======================================

    if len(df) < 5:

        return {
            "status": "skipped",
            "message":
                "ML anomaly detection requires at least 5 transactions",
            "total_records":
                len(df),
            "anomalies_detected":
                0,
            "results":
                []
        }


    # ======================================
    # COPY DATA
    # ======================================

    data = df.copy()


    # ======================================
    # CLEAN AMOUNT
    # ======================================

    data["amount"] = pd.to_numeric(
        data["amount"],
        errors="coerce"
    )

    data["amount"] = data[
        "amount"
    ].fillna(0)


    # ======================================
    # CLEAN DATE
    # ======================================

    data["date"] = pd.to_datetime(
        data["date"],
        errors="coerce"
    )


    # ======================================
    # CREATE DATE FEATURES
    # ======================================

    data["year"] = (
        data["date"]
        .dt.year
        .fillna(0)
    )

    data["month"] = (
        data["date"]
        .dt.month
        .fillna(0)
    )

    data["day"] = (
        data["date"]
        .dt.day
        .fillna(0)
    )


    # ======================================
    # ENCODE TRANSACTION TYPE
    # ======================================

    data["type"] = (
        data["type"]
        .fillna("unknown")
        .astype(str)
    )

    encoder = LabelEncoder()

    data["type_encoded"] = encoder.fit_transform(
        data["type"]
    )


    # ======================================
    # CALCULATE AMOUNT DEVIATION
    # ======================================

    median_amount = data[
        "amount"
    ].median()

    if median_amount == 0:

        data["amount_deviation"] = (
            data["amount"]
        )

    else:

        data["amount_deviation"] = (
            abs(
                data["amount"]
                - median_amount
            )
            / median_amount
        )


    # ======================================
    # ML FEATURES
    # ======================================

    features = data[
        [
            "amount",
            "type_encoded",
            "year",
            "month",
            "day",
            "amount_deviation"
        ]
    ]


    # ======================================
    # CREATE MODEL
    # ======================================

    model = IsolationForest(
        contamination=contamination,
        random_state=42
    )


    # ======================================
    # TRAIN MODEL
    # ======================================

    model.fit(
        features
    )


    # ======================================
    # PREDICT
    # ======================================

    predictions = model.predict(
        features
    )

    anomaly_scores = model.decision_function(
        features
    )


    # ======================================
    # STORE ML RESULTS
    # ======================================

    data["ml_prediction"] = (
        predictions
    )

    data["ml_anomaly_score"] = (
        anomaly_scores
    )


    # ======================================
    # CONVERT PREDICTION
    # ======================================

    data["ml_status"] = data[
        "ml_prediction"
    ].apply(
        lambda x:
            "ANOMALY"
            if x == -1
            else "NORMAL"
    )


    # ======================================
    # BUILD RESULT
    # ======================================

    results = []

    for index, row in data.iterrows():

        results.append({

            "name":
                row["name"],

            "date":
                str(row["date"]),

            "amount":
                float(
                    row["amount"]
                ),

            "type":
                row["type"],

            "amount_deviation":
                round(
                    float(
                        row[
                            "amount_deviation"
                        ]
                    ),
                    4
                ),

            "ml_anomaly_score":
                round(
                    float(
                        row[
                            "ml_anomaly_score"
                        ]
                    ),
                    4
                ),

            "ml_status":
                row["ml_status"]
        })


    # ======================================
    # SAVE VERSIONED MODEL (MLOps)
    # ======================================

    model_version = None

    try:
        from .model_registry import save_model

        model_record = save_model(
            model,
            {
                "algorithm": "IsolationForest",
                "contamination": contamination,
                "training_records": int(len(features)),
                "anomalies_detected": int(
                    (data["ml_status"] == "ANOMALY").sum()
                ),
                "features": list(features.columns),
                "amount_median": float(median_amount),
                "amount_mean": float(data["amount"].mean())
            }
        )

        model_version = model_record["version"]

    except Exception:
        # Model storage must never break reconciliation
        model_version = None


    # ======================================
    # FINAL RESPONSE
    # ======================================

    return {

        "status":
            "success",

        "total_records":
            len(results),

        "anomalies_detected":
            sum(
                1
                for r in results
                if r["ml_status"]
                == "ANOMALY"
            ),

        "model_version":
            model_version,

        "features_used": [
            "amount",
            "transaction_type",
            "year",
            "month",
            "day",
            "amount_deviation"
        ],

        "results":
            results
    }