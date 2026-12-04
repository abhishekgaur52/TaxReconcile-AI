import math
from itertools import combinations

import numpy as np
import pandas as pd
from rapidfuzz import fuzz, process

from .matcher import (
    AMOUNT_TOLERANCE,
    DATE_TOLERANCE_DAYS,
    MIN_NAME_SCORE,
    amounts_equal,
    calculate_match_score,
    calculate_name_similarity,
    date_difference_days,
)

MATCH_THRESHOLD = 60
MAX_GROUP_SIZE = 6
MAX_GROUP_CANDIDATES = 12
NAME_CHUNK = 500


# -----------------------------------
# HELPERS
# -----------------------------------

def _prep_name(value):
    return str(value).upper().strip()


def _norm_type(value):
    return str(value).lower().strip()


def _date_key(value):
    try:
        return pd.Timestamp(value).normalize()
    except (ValueError, TypeError):
        return None


def _to_float(value):
    try:
        return float(value)
    except (ValueError, TypeError):
        return float("nan")


def _day_number(value):
    """Whole days since 1970-01-01 (huge value if the date is invalid)."""
    try:
        return pd.Timestamp(value).normalize().value // 86_400_000_000_000
    except (ValueError, TypeError):
        return 10 ** 9


def _tds_value(record):
    """None = this file has no TDS column (check is skipped)."""
    if "tds" not in record:
        return None
    try:
        value = float(record["tds"])
    except (ValueError, TypeError):
        return 0.0
    return 0.0 if math.isnan(value) else value


def _find_group(candidates, target_amount):
    """Find 2..N records whose amounts add up to target_amount."""
    candidates = candidates[:MAX_GROUP_CANDIDATES]

    for size in range(2, min(MAX_GROUP_SIZE, len(candidates)) + 1):
        for group in combinations(candidates, size):
            total = sum(float(record["amount"]) for _, record in group)
            if abs(total - float(target_amount)) <= AMOUNT_TOLERANCE:
                return list(group)

    return None


def _classify(g, u, scores):
    """Returns (status, issues, date_difference_days)."""

    amount_match = amounts_equal(g["amount"], u["amount"])
    diff_days = date_difference_days(g["date"], u["date"])
    date_match = diff_days == 0
    type_match = _norm_type(g["type"]) == _norm_type(u["type"])
    name_match = scores["name_score"] >= 80

    g_tds, u_tds = _tds_value(g), _tds_value(u)
    tds_match = (
        g_tds is None or u_tds is None or amounts_equal(g_tds, u_tds)
    )

    issues = []

    if not name_match:
        issues.append("NAME_MISMATCH")
    if not amount_match:
        issues.append("AMOUNT_MISMATCH")
    if not date_match:
        issues.append("DATE_MISMATCH")
    if not type_match:
        issues.append("TYPE_MISMATCH")
    if not tds_match:
        issues.append("TDS_MISMATCH")

    if name_match and amount_match and date_match and type_match:
        status = "MATCH" if tds_match else "TDS_MISMATCH"

    # Same transaction, only the date is different
    elif name_match and amount_match and type_match:
        status = "DATE_MISMATCH"

    elif name_match and date_match and type_match:
        status = "MISMATCH"

    elif scores["final_score"] >= 70:
        status = "PARTIAL_MATCH"

    else:
        status = "MISMATCH"

    return status, issues, diff_days


def _build_row(g, u, scores, note=None):

    status, issues, diff_days = _classify(g, u, scores)

    row = {
        "government_name": g["name"],
        "user_name": u["name"],

        "government_date": str(g["date"]),
        "user_date": str(u["date"]),

        "government_amount": g["amount"],
        "user_amount": u["amount"],

        "government_type": g["type"],
        "user_type": u["type"],

        "name_similarity": scores["name_score"],
        "amount_similarity": scores["amount_score"],
        "date_similarity": scores["date_score"],
        "type_similarity": scores["type_score"],

        "final_score": scores["final_score"],

        "issues": issues,
        "date_difference_days": diff_days,

        "status": status
    }

    g_tds, u_tds = _tds_value(g), _tds_value(u)
    if g_tds is not None:
        row["government_tds"] = g_tds
    if u_tds is not None:
        row["user_tds"] = u_tds

    category = g.get("category") or u.get("category")
    if category:
        row["category"] = category

    if note:
        row["match_note"] = note

    return row


def _missing_row(record, side):
    other = "user" if side == "government" else "government"

    row = {
        f"{side}_name": record["name"],
        f"{side}_date": str(record["date"]),
        f"{side}_amount": record["amount"],
        f"{side}_type": record["type"],
        "issues": [],
        "status": (
            "MISSING_IN_USER" if side == "government"
            else "MISSING_IN_GOVERNMENT"
        )
    }

    tds = _tds_value(record)
    if tds is not None:
        row[f"{side}_tds"] = tds

    if record.get("category"):
        row["category"] = record["category"]

    return row


def _aggregate_info(group, template):
    """Combine several records into one virtual record."""
    info = {
        "name": group[0][1]["name"],
        "date": template["date"],
        "amount": sum(float(r["amount"]) for _, r in group),
        "type": template["type"],
    }
    if all("tds" in r for _, r in group):
        info["tds"] = sum(_tds_value(r) or 0.0 for _, r in group)
    categories = [r.get("category") for _, r in group if r.get("category")]
    if categories:
        info["category"] = categories[0]
    return info


def _bucket(records, used):
    buckets = {}
    for index, record in enumerate(records):
        if index in used:
            continue
        key = (_norm_type(record["type"]), _date_key(record["date"]))
        buckets.setdefault(key, []).append(index)
    return buckets


# -----------------------------------
# RECONCILIATION
# -----------------------------------

def reconcile_data(government_df, user_df):

    gov = government_df.to_dict("records")
    usr = user_df.to_dict("records")

    rows = {}          # sort key -> result row
    gov_used = set()
    user_used = set()

    # ---------------------------------------------
    # PASS 1: one government record = several user
    #         records (e.g. split broker trades)
    # ---------------------------------------------
    user_buckets = _bucket(usr, user_used)

    for gi, g in enumerate(gov):

        key = (_norm_type(g["type"]), _date_key(g["date"]))
        candidates = [
            (ui, usr[ui])
            for ui in user_buckets.get(key, [])
            if ui not in user_used
            and calculate_name_similarity(g["name"], usr[ui]["name"]) >= 80
        ]

        if len(candidates) < 2:
            continue

        if any(amounts_equal(u["amount"], g["amount"]) for _, u in candidates):
            continue

        group = _find_group(candidates, g["amount"])

        if not group:
            continue

        info = _aggregate_info(group, g)
        scores = calculate_match_score(g, info)

        rows[(gi, 0)] = _build_row(
            g, info, scores,
            note=(
                f"AGGREGATED: {len(group)} user records add up "
                "to this government amount"
            )
        )

        gov_used.add(gi)
        user_used.update(ui for ui, _ in group)

    # ---------------------------------------------
    # PASS 2: one user record = several government
    #         records
    # ---------------------------------------------
    gov_buckets = _bucket(gov, gov_used)

    for ui, u in enumerate(usr):

        if ui in user_used:
            continue

        key = (_norm_type(u["type"]), _date_key(u["date"]))
        candidates = [
            (gi, gov[gi])
            for gi in gov_buckets.get(key, [])
            if gi not in gov_used
            and calculate_name_similarity(gov[gi]["name"], u["name"]) >= 80
        ]

        if len(candidates) < 2:
            continue

        if any(amounts_equal(g["amount"], u["amount"]) for _, g in candidates):
            continue

        group = _find_group(candidates, u["amount"])

        if not group:
            continue

        info = _aggregate_info(group, u)
        scores = calculate_match_score(info, u)

        rows[(min(gi for gi, _ in group), 1)] = _build_row(
            info, u, scores,
            note=(
                f"AGGREGATED: {len(group)} government records add up "
                "to this user amount"
            )
        )

        gov_used.update(gi for gi, _ in group)
        user_used.add(ui)

    # ---------------------------------------------
    # PASS 3: one-to-one best match
    # ---------------------------------------------
    gov_names = [_prep_name(r["name"]) for r in gov]
    usr_names = [_prep_name(r["name"]) for r in usr]

    if usr:
        # Everything except the name is cheap, so score all users at once
        # with numpy. Same formulas as matcher.calculate_*_similarity.
        usr_amount = np.array([_to_float(r["amount"]) for r in usr])
        usr_day = np.array([_day_number(r["date"]) for r in usr])

        type_names = sorted(
            {_norm_type(r["type"]) for r in gov + usr}
        )
        type_index = {t: i for i, t in enumerate(type_names)}
        type_matrix = np.array([
            [100.0 if a == b else fuzz.ratio(a, b) for b in type_names]
            for a in type_names
        ])
        usr_type = np.array(
            [type_index[_norm_type(r["type"])] for r in usr]
        )

    user_used_mask = np.zeros(len(usr), dtype=bool)
    for ui in user_used:
        user_used_mask[ui] = True

    for start in range(0, len(gov), NAME_CHUNK):

        end = min(start + NAME_CHUNK, len(gov))

        if usr_names:
            name_matrix = process.cdist(
                gov_names[start:end],
                usr_names,
                scorer=fuzz.token_sort_ratio,
                dtype=np.float64,
                workers=-1
            )

        for offset in range(end - start):

            gi = start + offset

            if gi in gov_used:
                continue

            g = gov[gi]

            if not usr:
                rows[(gi, 0)] = _missing_row(g, "government")
                continue

            name_scores = name_matrix[offset]

            # amount score
            g_amount = _to_float(g["amount"])
            difference = np.abs(usr_amount - g_amount)
            biggest = np.maximum(np.abs(usr_amount), abs(g_amount))
            with np.errstate(divide="ignore", invalid="ignore"):
                amount_scores = np.maximum(
                    0.0, (1 - difference / biggest) * 100
                )
            amount_scores = np.where(
                (usr_amount == 0) | (g_amount == 0), 0.0, amount_scores
            )
            amount_scores = np.where(
                difference <= AMOUNT_TOLERANCE, 100.0, amount_scores
            )
            amount_scores = np.nan_to_num(amount_scores)

            # date score
            day_gap = np.abs(usr_day - _day_number(g["date"]))
            date_scores = np.where(
                day_gap <= DATE_TOLERANCE_DAYS,
                100.0 - 20.0 * day_gap,
                0.0
            )

            # type score
            type_scores = type_matrix[type_index[_norm_type(g["type"])]][usr_type]

            final = np.round(
                name_scores * 0.40
                + amount_scores * 0.30
                + date_scores * 0.20
                + type_scores * 0.10,
                2
            )

            final = np.where(
                (name_scores >= MIN_NAME_SCORE) & (~user_used_mask),
                final,
                -1.0
            )

            best_user = int(np.argmax(final))
            best_score = float(final[best_user])

            # No reasonable match
            if best_score < MATCH_THRESHOLD:
                rows[(gi, 0)] = _missing_row(g, "government")
                continue

            best_scores = calculate_match_score(
                g,
                usr[best_user],
                name_score=float(name_scores[best_user])
            )

            rows[(gi, 0)] = _build_row(g, usr[best_user], best_scores)

            gov_used.add(gi)
            user_used.add(best_user)
            user_used_mask[best_user] = True

    results = [rows[key] for key in sorted(rows)]

    # ---------------------------------------------
    # Unmatched user records
    # ---------------------------------------------
    for ui, u in enumerate(usr):
        if ui not in user_used:
            results.append(_missing_row(u, "user"))

    return results


# -----------------------------------
# DUPLICATE DETECTION
# -----------------------------------

def find_duplicates(df):

    duplicates = []

    rows = df.reset_index(drop=True)
    records = rows.to_dict("records")

    # A duplicate needs the same amount, date and type, so only
    # records inside the same group ever need to be compared.
    groups = {}

    for index, record in enumerate(records):
        try:
            amount = float(record["amount"])
        except (ValueError, TypeError):
            continue

        key = (amount, record["date"], _norm_type(record["type"]))
        groups.setdefault(key, []).append(index)

    pairs = []

    for indexes in groups.values():
        for a in range(len(indexes)):
            for b in range(a + 1, len(indexes)):
                pairs.append((indexes[a], indexes[b]))

    for i, j in sorted(pairs):

        record1 = records[i]
        record2 = records[j]

        name_score = calculate_name_similarity(
            record1["name"],
            record2["name"]
        )

        if name_score >= 80:

            duplicates.append({
                "record_1": {
                    "name": record1["name"],
                    "date": str(record1["date"]),
                    "amount": record1["amount"],
                    "type": record1["type"]
                },

                "record_2": {
                    "name": record2["name"],
                    "date": str(record2["date"]),
                    "amount": record2["amount"],
                    "type": record2["type"]
                },

                "name_similarity": round(
                    name_score,
                    2
                ),

                "status": "POTENTIAL_DUPLICATE"
            })

    return duplicates


# -----------------------------------
# RECONCILIATION SCORE
# -----------------------------------

def calculate_score(results):

    if not results:
        return 0

    total_records = len(results)

    matched_records = sum(
        1
        for record in results
        if record["status"] == "MATCH"
    )

    score = (
        matched_records
        / total_records
    ) * 100

    return round(score, 2)
