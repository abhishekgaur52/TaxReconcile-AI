"""
Reconciled, validated dataset (Checkpoint 5).

Policy (change here if your practice differs):
  * both sides agree        -> that amount
  * both sides, amount differs -> HIGHER of the two (avoids under-reporting)
  * only one side           -> that side's amount
  * double-counted user line -> excluded (amount 0)
  * duplicate government line -> excluded, but dispute needed (not filing-ready)

Schedule hints are INDICATIVE only.
"""
import pandas as pd

from .matcher import amounts_equal

SCHEDULE_RULES = [
    (("salary",), "Schedule S - Income from Salary"),
    (("crypto", "vda", "virtual"), "Schedule VDA - Virtual Digital Assets"),
    (("stock", "share", "equity", "mutual fund", "securities",
      "capital", "sale", "redemption", "property"),
     "Schedule CG - Capital Gains"),
    (("interest",), "Schedule OS - Other Sources (Interest)"),
    (("dividend",), "Schedule OS - Other Sources (Dividend)"),
    (("rent",), "Schedule HP / OS - Rental income"),
]

USER_RESOLVED = ("DOUBLE_COUNTED_INCOME",)
GOV_DUPLICATE = ("DUPLICATE_GOVERNMENT_ENTRY",)

DISCLAIMER = (
    "Schedule mapping is indicative. Reconciliation lowers the chance of "
    "discrepancy notices but cannot guarantee none; have a tax professional "
    "review before filing."
)


def _schedule_hint(row):
    text = " ".join(
        str(row.get(k) or "")
        for k in ("category", "government_type", "user_type")
    ).lower()
    for keywords, schedule in SCHEDULE_RULES:
        if any(word in text for word in keywords):
            return schedule
    return "Unmapped - review manually"


def build_reconciled_dataset(results, findings):

    by_index = {}
    for f in findings:
        by_index.setdefault(f["result_index"], []).append(f)

    rows = []

    for index, r in enumerate(results):

        found = by_index.get(index, [])
        kinds = [f["type"] for f in found]

        g_amt, u_amt = r.get("government_amount"), r.get("user_amount")
        has_g, has_u = g_amt is not None, u_amt is not None

        if any(k in USER_RESOLVED + GOV_DUPLICATE for k in kinds):
            amount, basis = 0.0, "EXCLUDED_DUPLICATE"
        elif has_g and has_u:
            if amounts_equal(g_amt, u_amt):
                amount, basis = float(g_amt), "AGREED"
            else:
                amount, basis = max(float(g_amt), float(u_amt)), "HIGHER_OF_BOTH"
        elif has_g:
            amount, basis = float(g_amt), "GOVERNMENT_ONLY"
        else:
            amount, basis = float(u_amt), "USER_ONLY"

        if any(k in GOV_DUPLICATE for k in kinds):
            filing_ready = False
        elif any(k in USER_RESOLVED for k in kinds):
            filing_ready = True
        else:
            filing_ready = r.get("status") == "MATCH" and not found

        source = (
            "BOTH" if has_g and has_u
            else "GOVERNMENT_ONLY" if has_g
            else "USER_ONLY"
        )

        if r.get("government_tds") is not None:
            tds_credit = float(r["government_tds"])
        else:
            tds_credit = 0.0

        date_value = r.get("government_date") or r.get("user_date")

        rows.append({
            "record_id": f"R{index + 1:04d}",
            "name": r.get("government_name") or r.get("user_name"),
            "date": str(date_value)[:10] if date_value else None,
            "type": r.get("government_type") or r.get("user_type"),
            "reconciled_amount": amount,
            "amount_basis": basis,
            "tds_credit": tds_credit,
            "source": source,
            "status": r.get("status"),
            "schedule_hint": _schedule_hint(r),
            "filing_ready": filing_ready,
            "flags": kinds,
            "action_required": (
                None if filing_ready
                else (found[0]["description"] if found
                      else "Review this record manually.")
            ),
        })

    unresolved = [
        f for f in findings
        if f["type"] not in USER_RESOLVED
    ]

    if any(f["severity"] == "HIGH" for f in unresolved):
        risk = "HIGH"
    elif any(f["severity"] == "MEDIUM" for f in unresolved):
        risk = "MEDIUM"
    elif unresolved:
        risk = "LOW"
    else:
        risk = "NONE"

    needs_review = sum(1 for row in rows if not row["filing_ready"])

    return {
        "summary": {
            "total_rows": len(rows),
            "filing_ready_rows": len(rows) - needs_review,
            "needs_review_rows": needs_review,
            "excluded_duplicates": sum(
                1 for row in rows if row["amount_basis"] == "EXCLUDED_DUPLICATE"
            ),
            "total_reconciled_income": round(
                sum(row["reconciled_amount"] for row in rows), 2
            ),
            "total_tds_credit": round(
                sum(row["tds_credit"] for row in rows if row["amount_basis"] != "EXCLUDED_DUPLICATE"), 2
            ),
            "discrepancy_alert_risk": risk,
            "ready_to_file": needs_review == 0,
            "disclaimer": DISCLAIMER,
        },
        "rows": rows,
    }


def export_reconciled_dataset(dataset, path):

    rows = dataset["rows"]

    table = pd.DataFrame([
        {
            "Record ID": row["record_id"],
            "Name": row["name"],
            "Date": row["date"],
            "Type": row["type"],
            "Reconciled Amount": row["reconciled_amount"],
            "Amount Basis": row["amount_basis"],
            "TDS Credit": row["tds_credit"],
            "Source": row["source"],
            "Status": row["status"],
            "Schedule (indicative)": row["schedule_hint"],
            "Filing Ready": "YES" if row["filing_ready"] else "NO",
            "Flags": ", ".join(row["flags"]),
            "Action Required": row["action_required"],
        }
        for row in rows
    ])

    summary = pd.DataFrame(
        [{"Item": k.replace("_", " ").title(), "Value": v}
         for k, v in dataset["summary"].items()]
    )

    with pd.ExcelWriter(path) as writer:
        table.to_excel(writer, sheet_name="Reconciled Dataset", index=False)
        table[table["Filing Ready"] == "NO"].to_excel(
            writer, sheet_name="Needs Review", index=False
        )
        summary.to_excel(writer, sheet_name="Validation Summary", index=False)

    return path
