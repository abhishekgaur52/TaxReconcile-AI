import pandas as pd
from rapidfuzz import fuzz

# Matching tolerances
AMOUNT_TOLERANCE = 1.0       # rupees
DATE_TOLERANCE_DAYS = 2      # candidate matching window
MIN_NAME_SCORE = 50          # never pair unrelated parties


def amounts_equal(amount1, amount2, tolerance=AMOUNT_TOLERANCE):
    try:
        return abs(float(amount1) - float(amount2)) <= tolerance
    except (ValueError, TypeError):
        return False


def date_difference_days(date1, date2):
    try:
        return abs((pd.Timestamp(date1) - pd.Timestamp(date2)).days)
    except (ValueError, TypeError):
        return None


def calculate_name_similarity(name1, name2):

    name1 = str(name1).upper().strip()
    name2 = str(name2).upper().strip()

    return fuzz.token_sort_ratio(name1, name2)


def calculate_amount_similarity(amount1, amount2):

    try:
        amount1 = float(amount1)
        amount2 = float(amount2)

        if abs(amount1 - amount2) <= AMOUNT_TOLERANCE:
            return 100

        if amount1 == 0 or amount2 == 0:
            return 0

        difference = abs(amount1 - amount2)

        similarity = (
            1 - difference / max(abs(amount1), abs(amount2))
        ) * 100

        return max(0, similarity)

    except (ValueError, TypeError):
        return 0


def calculate_date_similarity(date1, date2):

    if date1 == date2:
        return 100

    difference = date_difference_days(date1, date2)

    # 1 day -> 80, 2 days -> 60, otherwise 0
    if difference is not None and difference <= DATE_TOLERANCE_DAYS:
        return 100 - 20 * difference

    return 0


def calculate_type_similarity(type1, type2):

    type1 = str(type1).lower().strip()
    type2 = str(type2).lower().strip()

    if type1 == type2:
        return 100

    return fuzz.ratio(type1, type2)


def calculate_match_score(
    government_record,
    user_record,
    name_score=None
):

    if name_score is None:
        name_score = calculate_name_similarity(
            government_record["name"],
            user_record["name"]
        )

    amount_score = calculate_amount_similarity(
        government_record["amount"],
        user_record["amount"]
    )

    date_score = calculate_date_similarity(
        government_record["date"],
        user_record["date"]
    )

    type_score = calculate_type_similarity(
        government_record["type"],
        user_record["type"]
    )

    # Weighted score
    final_score = (
        name_score * 0.40
        + amount_score * 0.30
        + date_score * 0.20
        + type_score * 0.10
    )

    return {
        "name_score": round(name_score, 2),
        "amount_score": round(amount_score, 2),
        "date_score": round(date_score, 2),
        "type_score": round(type_score, 2),
        "final_score": round(final_score, 2)
    }


def match_records(
    government_record,
    user_record
):

    scores = calculate_match_score(
        government_record,
        user_record
    )

    final_score = scores["final_score"]

    amount_match = (
        float(government_record["amount"])
        == float(user_record["amount"])
    )

    date_match = (
        government_record["date"]
        == user_record["date"]
    )

    type_match = (
        str(government_record["type"]).lower().strip()
        ==
        str(user_record["type"]).lower().strip()
    )

    name_match = scores["name_score"] >= 80

    # Exact reconciliation
    if (
        name_match
        and amount_match
        and date_match
        and type_match
    ):
        status = "MATCH"

    # Same transaction but some field differs
    elif (
        name_match
        and date_match
        and type_match
    ):
        status = "MISMATCH"

    # Reasonably similar transaction
    elif final_score >= 70:
        status = "PARTIAL_MATCH"

    else:
        status = "MISMATCH"

    return {
        "government_name":
            government_record["name"],

        "user_name":
            user_record["name"],

        "government_amount":
            government_record["amount"],

        "user_amount":
            user_record["amount"],

        "government_date":
            str(government_record["date"]),

        "user_date":
            str(user_record["date"]),

        "government_type":
            government_record["type"],

        "user_type":
            user_record["type"],

        "name_similarity":
            scores["name_score"],

        "amount_similarity":
            scores["amount_score"],

        "date_similarity":
            scores["date_score"],

        "type_similarity":
            scores["type_score"],

        "final_score":
            scores["final_score"],

        "amount_match":
            amount_match,

        "date_match":
            date_match,

        "type_match":
            type_match,

        "status":
            status
    }