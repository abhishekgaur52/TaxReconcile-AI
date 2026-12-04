"""
Tax-specific checks (Checkpoint 3).

Turns reconciliation rows into findings:
  AMOUNT_VARIANCE, MISMATCHED_SALE_DATE, DATE_MISMATCH, TYPE_MISMATCH,
  NAME_MISMATCH, MISSING_TDS_CREDIT, EXCESS_TDS_CLAIM,
  DOUBLE_COUNTED_INCOME, DUPLICATE_GOVERNMENT_ENTRY,
  UNREPORTED_INCOME, NOT_IN_GOVERNMENT_RECORDS
"""
from .matcher import (
    DATE_TOLERANCE_DAYS,
    amounts_equal,
    calculate_name_similarity,
    date_difference_days,
)

SALE_KEYWORDS = (
    "sale", "sell", "capital", "stock", "share", "equity", "crypto",
    "vda", "mutual fund", "redemption", "property", "securities", "trade",
)

MISSING_STATUSES = ("MISSING_IN_USER", "MISSING_IN_GOVERNMENT")


def _money(value):
    try:
        return f"₹{float(value):,.2f}"
    except (ValueError, TypeError):
        return "-"


def _date(value):
    return str(value)[:10] if value not in (None, "") else None


def _is_sale(row):
    text = " ".join(
        str(row.get(key) or "")
        for key in ("government_type", "user_type", "category")
    ).lower()
    return any(word in text for word in SALE_KEYWORDS)


def _similar(a, b):
    """a, b: dicts with name, amount, date, type."""
    # cheap checks first, fuzzy name last
    if not amounts_equal(a["amount"], b["amount"]):
        return False
    if str(a["type"]).lower().strip() != str(b["type"]).lower().strip():
        return False
    days = date_difference_days(a["date"], b["date"])
    if days is None or days > DATE_TOLERANCE_DAYS:
        return False
    return calculate_name_similarity(a["name"], b["name"]) >= 80


def _side(row, side):
    return {
        "name": row.get(f"{side}_name"),
        "amount": row.get(f"{side}_amount"),
        "date": row.get(f"{side}_date"),
        "type": row.get(f"{side}_type"),
    }


def detect_tax_findings(results):

    findings = []

    def add(kind, severity, description, index, row, **extra):
        gov_amount = row.get("government_amount")
        user_amount = row.get("user_amount")

        difference = None
        if gov_amount is not None and user_amount is not None:
            difference = round(float(gov_amount) - float(user_amount), 2)

        finding = {
            "finding_id": f"F{len(findings) + 1:03d}",
            "type": kind,
            "severity": severity,
            "description": description,
            "result_index": index,
            "status": row.get("status"),
            "name": row.get("government_name") or row.get("user_name"),
            "government_name": row.get("government_name"),
            "user_name": row.get("user_name"),
            "government_amount": gov_amount,
            "user_amount": user_amount,
            "difference": difference,
            "government_date": _date(row.get("government_date")),
            "user_date": _date(row.get("user_date")),
            "government_type": row.get("government_type"),
            "user_type": row.get("user_type"),
            "government_tds": row.get("government_tds"),
            "user_tds": row.get("user_tds"),
        }
        finding.update(extra)
        findings.append(finding)

    # matched rows (both sides present) are used to spot duplicates
    paired = [
        row for row in results
        if row.get("status") not in MISSING_STATUSES
    ]

    for index, row in enumerate(results):

        status = row.get("status")

        # --------------------------------------------
        # both sides present
        # --------------------------------------------
        if status not in MISSING_STATUSES:

            name = row.get("government_name")

            for issue in row.get("issues", []):

                if issue == "AMOUNT_MISMATCH":
                    gov = float(row["government_amount"])
                    usr = float(row["user_amount"])
                    pct = (
                        abs(gov - usr) / abs(gov) * 100
                        if gov else 100.0
                    )
                    add(
                        "AMOUNT_VARIANCE",
                        "HIGH" if pct > 10 else "MEDIUM",
                        f"{name}: government reports {_money(gov)} but "
                        f"your records show {_money(usr)} "
                        f"({pct:.1f}% difference).",
                        index, row,
                        percentage_difference=round(pct, 2),
                    )

                elif issue == "DATE_MISMATCH":
                    days = row.get("date_difference_days")
                    sale = _is_sale(row)
                    add(
                        "MISMATCHED_SALE_DATE" if sale else "DATE_MISMATCH",
                        "HIGH" if sale else "MEDIUM",
                        f"{name}: government date {_date(row.get('government_date'))} "
                        f"differs from your date {_date(row.get('user_date'))} "
                        f"by {days} day(s)."
                        + (" Sale dates decide the capital-gains period."
                           if sale else ""),
                        index, row,
                        date_difference_days=days,
                    )

                elif issue == "TYPE_MISMATCH":
                    add(
                        "TYPE_MISMATCH", "MEDIUM",
                        f"{name}: government classifies this as "
                        f"'{row.get('government_type')}' but your records "
                        f"say '{row.get('user_type')}'.",
                        index, row,
                    )

                elif issue == "NAME_MISMATCH":
                    add(
                        "NAME_MISMATCH", "MEDIUM",
                        f"Party names differ: '{row.get('government_name')}' "
                        f"(government) vs '{row.get('user_name')}' (yours). "
                        "Confirm this is the same payer.",
                        index, row,
                    )

                elif issue == "TDS_MISMATCH":
                    g_tds = float(row.get("government_tds") or 0)
                    u_tds = float(row.get("user_tds") or 0)
                    if g_tds > u_tds:
                        add(
                            "MISSING_TDS_CREDIT", "HIGH",
                            f"{name}: government shows TDS of {_money(g_tds)} "
                            f"but your records show {_money(u_tds)}. "
                            "You may be missing a TDS credit.",
                            index, row,
                            tds_difference=round(g_tds - u_tds, 2),
                        )
                    else:
                        add(
                            "EXCESS_TDS_CLAIM", "HIGH",
                            f"{name}: your records show TDS of {_money(u_tds)} "
                            f"but government shows only {_money(g_tds)}. "
                            "The deductor may not have reported it.",
                            index, row,
                            tds_difference=round(u_tds - g_tds, 2),
                        )

        # --------------------------------------------
        # government record with no user record
        # --------------------------------------------
        elif status == "MISSING_IN_USER":

            gov_record = _side(row, "government")

            duplicate_of = next(
                (
                    other for other in paired
                    if other.get("government_name") is not None
                    and _similar(gov_record, _side(other, "government"))
                ),
                None,
            )

            if duplicate_of is not None:
                add(
                    "DUPLICATE_GOVERNMENT_ENTRY", "HIGH",
                    f"{gov_record['name']}: the same transaction "
                    f"({_money(gov_record['amount'])} on "
                    f"{_date(gov_record['date'])}) appears more than once "
                    "in the government record. Possible third-party "
                    "reporting error.",
                    index, row,
                )
            else:
                tds = row.get("government_tds") or 0
                add(
                    "UNREPORTED_INCOME", "HIGH",
                    f"{gov_record['name']}: government reports "
                    f"{_money(gov_record['amount'])} that is not in your "
                    "records."
                    + (f" It carries TDS of {_money(tds)}." if tds else ""),
                    index, row,
                )

        # --------------------------------------------
        # user record with no government record
        # --------------------------------------------
        elif status == "MISSING_IN_GOVERNMENT":

            user_record = _side(row, "user")

            duplicate_of = next(
                (
                    other for other in paired
                    if other.get("user_name") is not None
                    and _similar(user_record, _side(other, "user"))
                ),
                None,
            )

            if duplicate_of is not None:
                add(
                    "DOUBLE_COUNTED_INCOME", "HIGH",
                    f"{user_record['name']}: {_money(user_record['amount'])} "
                    f"on {_date(user_record['date'])} is listed more than "
                    "once in your records but only once in the government "
                    "record. Counting it twice would overstate your income.",
                    index, row,
                )
            else:
                add(
                    "NOT_IN_GOVERNMENT_RECORDS", "LOW",
                    f"{user_record['name']}: {_money(user_record['amount'])} "
                    "is in your records but not in the government record "
                    "(possible third-party reporting gap). It is still "
                    "reportable income.",
                    index, row,
                )

    return findings


def summarize_findings(findings):
    counts = {}
    for finding in findings:
        counts[finding["type"]] = counts.get(finding["type"], 0) + 1
    return counts
