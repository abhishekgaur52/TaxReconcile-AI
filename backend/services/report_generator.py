def generate_report(
    government_df,
    user_df,
    results,
    government_duplicates,
    user_duplicates,
    anomalies,
    ml_anomalies,
    corrections,
    score,
    tax_findings=None,
    disputes=None,
    reconciled_dataset=None,
    warnings=None,
    ingestion=None,
    processing_time_seconds=None
):

    def count(status):
        return sum(
            1
            for record in results
            if record["status"] == status
        )

    tax_findings = tax_findings or []
    disputes = disputes or {}
    reconciled_summary = (reconciled_dataset or {}).get("summary", {})

    def finding_count(*types):
        return sum(
            1
            for finding in tax_findings
            if finding["type"] in types
        )

    return {

        "status": "success",

        "summary": {
            "government_records": len(government_df),
            "user_records": len(user_df),
            "matched": count("MATCH"),
            "mismatched": count("MISMATCH"),
            "partial_matches": count("PARTIAL_MATCH"),
            "date_mismatches": count("DATE_MISMATCH"),
            "tds_mismatches": count("TDS_MISMATCH"),
            "missing_in_user": count("MISSING_IN_USER"),
            "missing_in_government": count("MISSING_IN_GOVERNMENT"),
            "government_duplicates": len(government_duplicates),
            "user_duplicates": len(user_duplicates),
            "reconciliation_score": score,
            "total_anomalies": len(anomalies),
            "ml_anomalies_detected": ml_anomalies.get(
                "anomalies_detected",
                0
            ),
            "tax_findings": len(tax_findings),
            "tds_issues": finding_count(
                "MISSING_TDS_CREDIT",
                "EXCESS_TDS_CLAIM"
            ),
            "double_counted_income": finding_count(
                "DOUBLE_COUNTED_INCOME"
            ),
            "duplicate_government_entries": finding_count(
                "DUPLICATE_GOVERNMENT_ENTRY"
            ),
            "disputes": len(disputes.get("disputes", [])),
            "taxpayer_actions": len(disputes.get("taxpayer_actions", [])),
            "discrepancy_alert_risk": reconciled_summary.get(
                "discrepancy_alert_risk"
            ),
            "ready_to_file": reconciled_summary.get("ready_to_file"),
            "processing_time_seconds": processing_time_seconds
        },

        "warnings": warnings or [],

        "ingestion": ingestion or {},

        "duplicates": {
            "government": government_duplicates,
            "user": user_duplicates
        },

        "anomalies": anomalies,

        "ml_anomalies": ml_anomalies,

        "tax_findings": tax_findings,

        "disputes": disputes,

        "corrections": corrections,

        "reconciled_dataset": reconciled_dataset or {},

        "reconciliation_results": results
    }
