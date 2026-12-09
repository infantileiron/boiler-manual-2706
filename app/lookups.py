"""Manual lookups, completion receipts and the monthly headquarters report.

A lookup is registered against the manual generation that was live when the
consultation happened.  A receipt that arrives later copies that generation and
the consultation month, so backfilled receipts are never reattributed to a
newer manual edition or to the month in which they happened to arrive.
"""
import re
from datetime import datetime

from app import releases
from app.errors import BusinessError, Missing
from app.jsoncodec import MAX_RECORDS

PERIOD = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
LOOKUP_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}$")
RATE_PLACES = 6
EFFECT_TOLERANCE = 1e-6

SEED_BRANCHES = (("binhe", "滨河"), ("tadong", "塔东"))


def seed_branches(db):
    db.executemany("INSERT OR IGNORE INTO branches(code,name) VALUES (?,?)", SEED_BRANCHES)


def period_value(value, name="period"):
    if not isinstance(value, str) or not PERIOD.fullmatch(value):
        raise BusinessError(f"{name} must use the YYYY-MM form")
    return value


def previous_period(period):
    year, month = (int(part) for part in period.split("-"))
    year -= month == 1
    month = month - 1 or 12
    return f"{year:04d}-{month:02d}"


def instant(value, name):
    if not isinstance(value, str) or not 5 <= len(value) <= 40:
        raise BusinessError(f"{name} must be an ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    except ValueError as error:
        raise BusinessError(f"{name} must be an ISO 8601 timestamp") from error
    return parsed, parsed.isoformat(timespec="seconds")


def _rate(completed, lookups):
    return round(completed / lookups, RATE_PLACES) if lookups else None


def _branches(db):
    return {row["code"]: row["name"] for row in db.execute("SELECT code,name FROM branches")}


def register_lookups(db, entries):
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_RECORDS:
        raise BusinessError(f"Supply between 1 and {MAX_RECORDS} lookup entries")
    current = releases.active(db)
    if current is None:
        raise BusinessError("Publish a catalog before registering lookups")
    known = _branches(db)
    if not known:
        raise BusinessError("Branches have not been initialized")
    accepted, duplicates = [], []
    for raw in entries:
        if not isinstance(raw, dict):
            raise BusinessError("Each lookup entry must be an object")
        key = raw.get("id")
        if not isinstance(key, str) or not LOOKUP_ID.fullmatch(key):
            raise BusinessError("Invalid lookup id")
        branch = raw.get("branch")
        if branch not in known:
            raise BusinessError("Unknown branch", details={"branch": branch})
        consulted, consulted_at = instant(raw.get("consulted_at"), "consulted_at")
        generation = raw.get("generation", current["generation"])
        release = releases.get_release(db, generation)  # raises on unknown generation
        period = f"{consulted.year:04d}-{consulted.month:02d}"
        inserted = db.execute(
            "INSERT OR IGNORE INTO lookups(id,branch,generation,period,consulted_at) VALUES (?,?,?,?,?)",
            (key, branch, release["generation"], period, consulted_at)).rowcount == 1
        (accepted if inserted else duplicates).append(key)
    return {"accepted": accepted, "duplicates": duplicates}


def register_receipts(db, entries):
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_RECORDS:
        raise BusinessError(f"Supply between 1 and {MAX_RECORDS} receipt entries")
    recorded, duplicates, late = [], [], []
    for raw in entries:
        if not isinstance(raw, dict):
            raise BusinessError("Each receipt entry must be an object")
        lookup_id = raw.get("lookup_id")
        if not isinstance(lookup_id, str) or not LOOKUP_ID.fullmatch(lookup_id):
            raise BusinessError("Invalid lookup_id")
        completed = raw.get("completed")
        if type(completed) is not bool:
            raise BusinessError("completed must be boolean")
        _, received_at = instant(raw.get("received_at"), "received_at")
        lookup = db.execute("SELECT branch,generation,period FROM lookups WHERE id=?", (lookup_id,)).fetchone()
        if lookup is None:
            raise Missing("Receipt references a lookup that was never registered",
                          details={"lookup_id": lookup_id})
        inserted = db.execute(
            "INSERT OR IGNORE INTO receipts(lookup_id,generation,period,completed,received_at) "
            "VALUES (?,?,?,?,?)",
            (lookup_id, lookup["generation"], lookup["period"], int(completed), received_at)).rowcount == 1
        if inserted:
            recorded.append(lookup_id)
            if received_at[:7] != lookup["period"]:
                late.append(lookup_id)
        else:
            duplicates.append(lookup_id)
    return {"recorded": recorded, "duplicates": duplicates, "late": late,
            "recorded_count": len(recorded), "duplicate_count": len(duplicates), "late_count": len(late)}


def _period_rows(db, period):
    lookup_rows = db.execute(
        "SELECT branch,generation,COUNT(*) AS n FROM lookups WHERE period=? GROUP BY branch,generation",
        (period,)).fetchall()
    receipt_rows = db.execute(
        "SELECT l.branch AS branch,r.generation AS generation,r.completed AS completed,COUNT(*) AS n "
        "FROM receipts r JOIN lookups l ON l.id=r.lookup_id "
        "WHERE r.period=? GROUP BY l.branch,r.generation,r.completed", (period,)).fetchall()
    late_rows = db.execute(
        "SELECT l.branch AS branch,COUNT(*) AS n FROM receipts r JOIN lookups l ON l.id=r.lookup_id "
        "WHERE r.period=? AND substr(r.received_at,1,7)!=r.period GROUP BY l.branch", (period,)).fetchall()
    return lookup_rows, receipt_rows, late_rows


def _branch_block(db, names, period):
    lookup_rows, receipt_rows, late_rows = _period_rows(db, period)
    lookups, receipts, completed = {}, {}, {}
    by_generation = {}
    for row in lookup_rows:
        lookups[row["branch"]] = lookups.get(row["branch"], 0) + row["n"]
        by_generation.setdefault(row["branch"], {})[row["generation"]] = {"lookups": row["n"], "completed": 0}
    for row in receipt_rows:
        receipts[row["branch"]] = receipts.get(row["branch"], 0) + row["n"]
        if row["completed"]:
            completed[row["branch"]] = completed.get(row["branch"], 0) + row["n"]
            by_generation.setdefault(row["branch"], {}).setdefault(
                row["generation"], {"lookups": 0, "completed": 0})
            by_generation[row["branch"]][row["generation"]]["completed"] += row["n"]
    blocks = {}
    for branch in sorted(set(lookups) | set(receipts)):
        total_lookups = lookups.get(branch, 0)
        total_completed = completed.get(branch, 0)
        generation_rows = [
            {"generation": generation, **counts,
             "completion_rate": _rate(counts["completed"], counts["lookups"])}
            for generation, counts in sorted(by_generation.get(branch, {}).items())]
        blocks[branch] = {
            "branch": branch, "branch_name": names.get(branch, branch),
            "lookups": total_lookups, "receipts": receipts.get(branch, 0),
            "completed": total_completed, "pending": total_lookups - receipts.get(branch, 0),
            "completion_rate": _rate(total_completed, total_lookups),
            "late_receipts": next((row["n"] for row in late_rows if row["branch"] == branch), 0),
            "by_generation": generation_rows,
        }
    return blocks, sum(lookups.values()), sum(completed.values()), sum(receipts.values())


def _attach_comparison(blocks, previous):
    for branch, block in blocks.items():
        earlier = previous.get(branch)
        if earlier is None:
            block["previous"] = None
            block["rate_delta"] = None
            block["lookups_delta"] = block["lookups"]
            block["verdict"] = "new_branch"
            continue
        old_rate, new_rate = earlier["completion_rate"], block["completion_rate"]
        delta = round(new_rate - old_rate, RATE_PLACES) if (old_rate is not None and new_rate is not None) else None
        block["previous"] = {key: earlier[key] for key in
                             ("lookups", "completed", "completion_rate", "lookup_share")}
        block["rate_delta"] = delta
        block["lookups_delta"] = block["lookups"] - earlier["lookups"]
        if delta is None:
            block["verdict"] = "unknown"
        elif delta > EFFECT_TOLERANCE:
            block["verdict"] = "improved"
        elif delta < -EFFECT_TOLERANCE:
            block["verdict"] = "declined"
        else:
            block["verdict"] = "steady"


def _rate_change(current_blocks, previous_blocks, total_lookups, previous_lookups):
    if not previous_blocks or not previous_lookups:
        return None
    branches = set(current_blocks) | set(previous_blocks)
    structure_effect, within_effect = 0.0, 0.0
    for branch in branches:
        current = current_blocks.get(branch)
        earlier = previous_blocks.get(branch)
        weight_now = (current["lookups"] / total_lookups) if current and total_lookups else 0.0
        weight_then = (earlier["lookups"] / previous_lookups) if earlier and previous_lookups else 0.0
        rate_now = current["completion_rate"] if current and current["completion_rate"] is not None else 0.0
        rate_then = earlier["completion_rate"] if earlier and earlier["completion_rate"] is not None else 0.0
        structure_effect += (weight_now - weight_then) * rate_then
        within_effect += weight_now * (rate_now - rate_then)
    return {
        "structure_effect": round(structure_effect, RATE_PLACES),
        "within_branch_effect": round(within_effect, RATE_PLACES),
    }


def monthly_report(db, period, compare=None):
    period = period_value(period)
    compare = period_value(compare, "compare") if compare else previous_period(period)
    names = _branches(db)
    blocks, total_lookups, total_completed, total_receipts = _branch_block(db, names, period)
    previous_blocks, previous_lookups, previous_completed, _ = _branch_block(db, names, compare)
    total_rate = _rate(total_completed, total_lookups)
    previous_rate = _rate(previous_completed, previous_lookups)
    for block in blocks.values():
        block["lookup_share"] = round(block["lookups"] / total_lookups, RATE_PLACES) if total_lookups else None
    for block in previous_blocks.values():
        block["lookup_share"] = round(block["lookups"] / previous_lookups, RATE_PLACES) if previous_lookups else None
    _attach_comparison(blocks, previous_blocks)

    overall_delta = (round(total_rate - previous_rate, RATE_PLACES)
                     if total_rate is not None and previous_rate is not None else None)
    change = _rate_change(blocks, previous_blocks, total_lookups, previous_lookups)
    if change is not None and overall_delta is not None:
        residual = round(overall_delta - change["structure_effect"] - change["within_branch_effect"],
                         RATE_PLACES)
        change = {**change, "overall_delta": overall_delta, "residual": residual,
                  "reconciles": abs(residual) <= EFFECT_TOLERANCE}

    branch_lookup_sum = sum(block["lookups"] for block in blocks.values())
    branch_completed_sum = sum(block["completed"] for block in blocks.values())
    checks = [
        {"name": "branch_lookups_match_total",
         "ok": branch_lookup_sum == total_lookups,
         "detail": {"branches": branch_lookup_sum, "total": total_lookups}},
        {"name": "branch_completed_match_total",
         "ok": branch_completed_sum == total_completed,
         "detail": {"branches": branch_completed_sum, "total": total_completed}},
        {"name": "overall_rate_matches_counts",
         "ok": total_rate is None or total_rate == _rate(total_completed, total_lookups),
         "detail": {"rate": total_rate, "completed": total_completed, "lookups": total_lookups}},
        {"name": "rate_change_decomposition_closes",
         "ok": change is None or change["reconciles"],
         "detail": change},
    ]
    declined = [block["branch_name"] for block in blocks.values() if block["verdict"] == "declined"]
    if overall_delta is not None and overall_delta < -EFFECT_TOLERANCE and not declined:
        verdict_code, message = "structure_shift", (
            f"总办结率变化 {round(overall_delta * 100, 4)} 个百分点全部来自查阅量结构变化，"
            "各门店自身办结率没有退步")
    elif declined:
        verdict_code, message = "branch_decline", f"以下门店自身办结率退步：{'、'.join(declined)}"
    else:
        verdict_code, message = "stable", "各门店办结率与总体水平均无显著变化"
    return {
        "period": period, "compared_with": compare,
        "totals": {"lookups": total_lookups, "receipts": total_receipts,
                   "completed": total_completed, "pending": total_lookups - total_receipts,
                   "completion_rate": total_rate,
                   "previous": {"lookups": previous_lookups, "completed": previous_completed,
                                "completion_rate": previous_rate},
                   "rate_delta": overall_delta},
        "branches": [blocks[code] for code in sorted(blocks)],
        "rate_change_attribution": change,
        "reconciliation": {"ok": all(check["ok"] for check in checks), "checks": checks},
        "verdict": {"code": verdict_code, "message": message},
    }
