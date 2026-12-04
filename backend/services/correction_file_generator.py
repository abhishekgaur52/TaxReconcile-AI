import pandas as pd
import os


def generate_correction_file(corrections, output_path):
    """
    Convert correction results into an Excel file.
    """

    correction_list = corrections.get(
        "corrections",
        []
    )

    if not correction_list:
        return {
            "status": "success",
            "message": "No corrections required",
            "file": None
        }

    rows = []

    for correction in correction_list:

        rows.append({
            "Correction Type":
                correction.get("correction_type"),

            "Priority":
                correction.get("priority"),

            "Action":
                correction.get("action"),

            "Name":
                correction.get("name"),

            "Government Amount":
                correction.get("government_amount"),

            "User Amount":
                correction.get("user_amount"),

            "Difference":
                correction.get("difference"),

            "Date":
                correction.get("date"),

            "Government Date":
                correction.get("government_date"),

            "User Date":
                correction.get("user_date"),

            "Government TDS":
                correction.get("government_tds"),

            "User TDS":
                correction.get("user_tds"),

            "Type":
                correction.get("type"),

            "Amount Deviation":
                correction.get("amount_deviation"),

            "ML Anomaly Score":
                correction.get("ml_anomaly_score")
        })

    df = pd.DataFrame(rows)

    df.to_excel(
        output_path,
        index=False
    )

    return {
        "status": "success",
        "message": "Correction file generated successfully",
        "file": output_path,
        "total_corrections": len(rows)
    }