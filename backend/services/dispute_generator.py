"""
Dispute / feedback file generator (Checkpoint 4).

Splits findings into
  disputes          -> errors in the GOVERNMENT record (to send to the department)
  taxpayer_actions  -> things the TAXPAYER must fix or declare
  informational     -> no action required, shown for completeness

NOTE: categories and `portal_feedback_hint` are generic. Map them to the exact
options of the tax portal you submit to before filing.
"""
import json
from datetime import datetime, timezone

import pandas as pd

SCHEMA_VERSION = "1.0"

DISCLAIMER = (
    "Generated automatically from the uploaded files. Review every item and "
    "attach supporting documents before submitting. Category names are "
    "generic; map them to the portal's feedback options."
)


def _gov_view(f):
    return {
        "name": f.get("government_name"),
        "date": f.get("government_date"),
        "amount": f.get("government_amount"),
        "type": f.get("government_type"),
        "tds": f.get("government_tds"),
    }


def _user_view(f):
    return {
        "name": f.get("user_name"),
        "date": f.get("user_date"),
        "amount": f.get("user_amount"),
        "type": f.get("user_type"),
        "tds": f.get("user_tds"),
    }


def build_dispute_file(findings, context=None):

    disputes, actions, informational = [], [], []

    def dispute(f, category, requested, evidence, hint, reported, claimed):
        disputes.append({
            "dispute_id": f"D{len(disputes) + 1:03d}",
            "finding_id": f["finding_id"],
            "category": category,
            "severity": f["severity"],
            "government_record": _gov_view(f),
            "taxpayer_record": _user_view(f),
            "reported_value": reported,
            "claimed_value": claimed,
            "reason": f["description"],
            "requested_action": requested,
            "evidence_required": evidence,
            "portal_feedback_hint": hint,
        })

    def action(f, category, recommended, options=None):
        item = {
            "action_id": f"A{len(actions) + 1:03d}",
            "finding_id": f["finding_id"],
            "category": category,
            "severity": f["severity"],
            "description": f["description"],
            "recommended_action": recommended,
            "government_record": _gov_view(f),
            "taxpayer_record": _user_view(f),
        }
        if options:
            item["options"] = options
        actions.append(item)

    for f in findings:

        kind = f["type"]
        gov_amount = f.get("government_amount")
        user_amount = f.get("user_amount")

        if kind == "DUPLICATE_GOVERNMENT_ENTRY":
            dispute(
                f, "DUPLICATE_ENTRY",
                "Exclude the duplicate entry; the transaction occurred once.",
                ["Bank / broker statement showing a single transaction"],
                "Information is duplicate",
                gov_amount, 0,
            )

        elif kind == "AMOUNT_VARIANCE":
            if float(gov_amount) > float(user_amount):
                dispute(
                    f, "INCORRECT_AMOUNT",
                    f"Correct the reported amount from {gov_amount} to {user_amount}.",
                    ["Bank / broker statement", "Contract note or certificate"],
                    "Information is partially correct / amount differs",
                    gov_amount, user_amount,
                )
            else:
                action(
                    f, "REPORT_HIGHER_AMOUNT",
                    "Your records show more than the government record. "
                    "Report the actual (higher) amount and keep the evidence.",
                )

        elif kind in ("MISMATCHED_SALE_DATE", "DATE_MISMATCH"):
            dispute(
                f, "INCORRECT_DATE",
                f"Correct the transaction date from {f.get('government_date')} "
                f"to {f.get('user_date')}.",
                ["Contract note / trade confirmation", "Bank statement entry"],
                "Information is partially correct / date differs",
                f.get("government_date"), f.get("user_date"),
            )

        elif kind == "TYPE_MISMATCH":
            dispute(
                f, "INCORRECT_CATEGORY",
                f"Correct the income category from "
                f"'{f.get('government_type')}' to '{f.get('user_type')}'.",
                ["Document showing the nature of the income"],
                "Information is partially correct / category differs",
                f.get("government_type"), f.get("user_type"),
            )

        elif kind == "EXCESS_TDS_CLAIM":
            dispute(
                f, "TDS_NOT_REFLECTED",
                "Ask the deductor to correct or file the TDS return so the "
                "credit appears in the government record.",
                ["TDS certificate (Form 16 / 16A)", "Bank credit showing net amount"],
                "TDS credit not reflected",
                f.get("government_tds"), f.get("user_tds"),
            )

        elif kind == "MISSING_TDS_CREDIT":
            action(
                f, "CLAIM_TDS_CREDIT",
                "Government shows TDS you have not recorded. Add it and "
                "claim the credit in your return.",
            )

        elif kind == "UNREPORTED_INCOME":
            action(
                f, "VERIFY_AND_DECLARE_OR_DISPUTE",
                "Check whether this income is yours.",
                options=[
                    "If it is yours: add it to your records and include it in the return.",
                    "If it is not yours: submit feedback that the information "
                    "does not relate to you.",
                ],
            )

        elif kind == "DOUBLE_COUNTED_INCOME":
            action(
                f, "REMOVE_DUPLICATE_FROM_RETURN",
                "Remove the duplicate line from your records; count this "
                "income once.",
            )

        elif kind == "NAME_MISMATCH":
            action(
                f, "VERIFY_PARTY",
                "Confirm the payer identity; if the government record "
                "belongs to another party, dispute it.",
            )

        elif kind == "NOT_IN_GOVERNMENT_RECORDS":
            informational.append({
                "finding_id": f["finding_id"],
                "category": "REPORT_VOLUNTARILY",
                "description": f["description"],
                "taxpayer_record": _user_view(f),
            })

    return {
        "schema_version": SCHEMA_VERSION,
        "document_type": "TAX_RECORD_DISPUTE_AND_FEEDBACK",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "context": context or {},
        "summary": {
            "disputes": len(disputes),
            "taxpayer_actions": len(actions),
            "informational": len(informational),
        },
        "disputes": disputes,
        "taxpayer_actions": actions,
        "informational": informational,
        "disclaimer": DISCLAIMER,
    }


def export_dispute_files(document, json_path, xlsx_path):

    with open(json_path, "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2, default=str)

    dispute_rows = [
        {
            "Dispute ID": d["dispute_id"],
            "Category": d["category"],
            "Severity": d["severity"],
            "Name": d["government_record"]["name"],
            "Government Value": d["reported_value"],
            "Taxpayer Value": d["claimed_value"],
            "Reason": d["reason"],
            "Requested Action": d["requested_action"],
            "Evidence Required": "; ".join(d["evidence_required"]),
            "Portal Feedback Hint": d["portal_feedback_hint"],
        }
        for d in document["disputes"]
    ]

    action_rows = [
        {
            "Action ID": a["action_id"],
            "Category": a["category"],
            "Severity": a["severity"],
            "Description": a["description"],
            "Recommended Action": a["recommended_action"],
            "Options": " | ".join(a.get("options", [])),
        }
        for a in document["taxpayer_actions"]
    ]

    with pd.ExcelWriter(xlsx_path) as writer:
        pd.DataFrame(
            dispute_rows or [{"Message": "No disputes against government records"}]
        ).to_excel(writer, sheet_name="Disputes", index=False)
        pd.DataFrame(
            action_rows or [{"Message": "No taxpayer actions"}]
        ).to_excel(writer, sheet_name="Taxpayer Actions", index=False)

    return {"json": json_path, "xlsx": xlsx_path}
