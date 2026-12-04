def generate_corrections(results, anomalies, ml_anomalies):

    corrections = []

    # --------------------------------
    # RECONCILIATION CORRECTIONS
    # --------------------------------

    for record in results:

        status = record.get("status")

        if status == "MISMATCH":

            government_amount = record.get(
                "government_amount", 0
            )

            user_amount = record.get(
                "user_amount", 0
            )

            difference = (
                government_amount
                - user_amount
            )

            corrections.append({

                "correction_type":
                    "AMOUNT_MISMATCH",

                "priority":
                    "HIGH",

                "action":
                    "Review and correct the transaction amount",

                "name":
                    record.get(
                        "government_name"
                    ),

                "government_amount":
                    government_amount,

                "user_amount":
                    user_amount,

                "difference":
                    difference
            })

        elif status == "DATE_MISMATCH":

            corrections.append({

                "correction_type":
                    "DATE_MISMATCH",

                "priority":
                    "HIGH",

                "action":
                    "Verify the transaction date against the statement and correct the wrong record",

                "name":
                    record.get(
                        "government_name"
                    ),

                "amount":
                    record.get(
                        "government_amount"
                    ),

                "government_date":
                    record.get(
                        "government_date"
                    ),

                "user_date":
                    record.get(
                        "user_date"
                    ),

                "type":
                    record.get(
                        "government_type"
                    )
            })

        elif status == "TDS_MISMATCH":

            corrections.append({

                "correction_type":
                    "TDS_MISMATCH",

                "priority":
                    "HIGH",

                "action":
                    "Reconcile the TDS credit with the TDS certificate and claim the correct amount",

                "name":
                    record.get(
                        "government_name"
                    ),

                "amount":
                    record.get(
                        "government_amount"
                    ),

                "government_tds":
                    record.get(
                        "government_tds"
                    ),

                "user_tds":
                    record.get(
                        "user_tds"
                    ),

                "date":
                    record.get(
                        "government_date"
                    ),

                "type":
                    record.get(
                        "government_type"
                    )
            })

        elif status == "PARTIAL_MATCH":

            corrections.append({

                "correction_type":
                    "PARTIAL_MATCH_REVIEW",

                "priority":
                    "MEDIUM",

                "action":
                    "Manually verify this partially matching pair: "
                    + ", ".join(
                        record.get("issues", [])
                    ),

                "name":
                    record.get(
                        "government_name"
                    ),

                "government_amount":
                    record.get(
                        "government_amount"
                    ),

                "user_amount":
                    record.get(
                        "user_amount"
                    ),

                "date":
                    record.get(
                        "government_date"
                    ),

                "type":
                    record.get(
                        "government_type"
                    )
            })

        elif status == "MISSING_IN_USER":

            corrections.append({

                "correction_type":
                    "MISSING_USER_RECORD",

                "priority":
                    "HIGH",

                "action":
                    "Add the government-reported transaction to user records",

                "name":
                    record.get(
                        "government_name"
                    ),

                "amount":
                    record.get(
                        "government_amount"
                    ),

                "date":
                    record.get(
                        "government_date"
                    ),

                "type":
                    record.get(
                        "government_type"
                    )
            })

        elif status == "MISSING_IN_GOVERNMENT":

            corrections.append({

                "correction_type":
                    "MISSING_GOVERNMENT_RECORD",

                "priority":
                    "MEDIUM",

                "action":
                    "Review whether this transaction should be reported to the government",

                "name":
                    record.get(
                        "user_name"
                    ),

                "amount":
                    record.get(
                        "user_amount"
                    ),

                "date":
                    record.get(
                        "user_date"
                    ),

                "type":
                    record.get(
                        "user_type"
                    )
            })

    # --------------------------------
    # ML ANOMALIES
    # --------------------------------

    for record in ml_anomalies.get(
        "results",
        []
    ):

        if record.get(
            "ml_status"
        ) == "ANOMALY":

            corrections.append({

                "correction_type":
                    "ML_ANOMALY",

                "priority":
                    "HIGH",

                "action":
                    "Manually review unusual transaction",

                "name":
                    record.get("name"),

                "amount":
                    record.get("amount"),

                "date":
                    record.get("date"),

                "type":
                    record.get("type"),

                "amount_deviation":
                    record.get(
                        "amount_deviation"
                    ),

                "ml_anomaly_score":
                    record.get(
                        "ml_anomaly_score"
                    )
            })

    return {

        "total_corrections":
            len(corrections),

        "corrections":
            corrections
    }