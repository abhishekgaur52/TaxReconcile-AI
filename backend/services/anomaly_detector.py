def detect_amount_anomaly(amount, threshold=100000):

    try:
        amount = float(amount)

        if abs(amount) >= threshold:
            return {
                "is_anomaly": True,
                "reason": "HIGH_VALUE_TRANSACTION",
                "amount": amount
            }

        return {
            "is_anomaly": False
        }

    except (ValueError, TypeError):

        return {
            "is_anomaly": True,
            "reason": "INVALID_AMOUNT"
        }


def detect_difference_anomaly(
    government_amount,
    user_amount,
    threshold=0.10
):

    try:
        government_amount = float(government_amount)
        user_amount = float(user_amount)

        if government_amount == 0:
            return {
                "is_anomaly": False
            }

        difference = abs(
            government_amount - user_amount
        )

        percentage_difference = (
            difference / abs(government_amount)
        )

        if percentage_difference > threshold:

            return {
                "is_anomaly": True,
                "reason": "SIGNIFICANT_AMOUNT_DIFFERENCE",
                "government_amount": government_amount,
                "user_amount": user_amount,
                "difference": difference,
                "percentage_difference":
                    round(
                        percentage_difference * 100,
                        2
                    )
            }

        return {
            "is_anomaly": False
        }

    except (ValueError, TypeError):

        return {
            "is_anomaly": True,
            "reason": "INVALID_AMOUNT"
        }


def detect_record_anomalies(results):

    anomalies = []

    for result in results:

        status = result.get("status")

        # Mismatch
        if status == "MISMATCH":

            government_amount = result.get(
                "government_amount"
            )

            user_amount = result.get(
                "user_amount"
            )

            difference_result = detect_difference_anomaly(
                government_amount,
                user_amount
            )

            anomalies.append({
                "type": "RECONCILIATION_ANOMALY",
                "status": status,
                "reason":
                    difference_result.get(
                        "reason"
                    ),
                "details": difference_result
            })

        # Date / TDS / partial mismatches
        elif status in (
            "DATE_MISMATCH",
            "TDS_MISMATCH",
            "PARTIAL_MATCH"
        ):

            anomalies.append({
                "type": "RECONCILIATION_ANOMALY",
                "status": status,
                "reason":
                    "Issues found: "
                    + (
                        ", ".join(result.get("issues", []))
                        or status
                    ),
                "details": {
                    "issues": result.get("issues", []),
                    "government_date":
                        result.get("government_date"),
                    "user_date":
                        result.get("user_date"),
                    "government_tds":
                        result.get("government_tds"),
                    "user_tds":
                        result.get("user_tds")
                }
            })

        # Missing from user
        elif status == "MISSING_IN_USER":

            anomalies.append({
                "type": "MISSING_RECORD",
                "status": status,
                "reason":
                    "Government transaction not found in user records",
                "record": result
            })

        # Missing from government
        elif status == "MISSING_IN_GOVERNMENT":

            anomalies.append({
                "type": "MISSING_RECORD",
                "status": status,
                "reason":
                    "User transaction not found in government records",
                "record": result
            })

    return anomalies