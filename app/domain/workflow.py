from hashlib import sha256

from .engine import bounded, evaluate, manual_snapshot, principal, visible_manuals


def remember(payload, records, policy, context):
    turn_ref = bounded(payload.get("turn_ref"), "问题流水号", 100)
    branch = bounded(payload.get("branch"), "直营网点", 50)
    actor = principal(context)
    snapshot = manual_snapshot(visible_manuals(records, actor, branch), context)
    reference = sha256(f"{actor!r}:{branch!r}:{turn_ref!r}:{snapshot[0]}".encode()).hexdigest()[:24]
    turn_id = "CL-turn-" + reference
    existing = next((row for row in records if row["id"] == turn_id), None)
    if existing and existing["snapshot"] == snapshot:
        return {"response": {"turn_id": turn_id, "manual": existing["manual"]}}
    citations = evaluate(payload, records, policy, context)
    if not citations["items"]:
        raise ValueError("只有当前有依据的回答可以成为会话上下文")
    turn = {"id": turn_id, "kind": "turn", "actor": actor, "branch": branch,
            "snapshot": snapshot, "manual": citations["items"][0]["id"]}
    return {"changes": [turn], "response": {"turn_id": turn_id, "manual": turn["manual"]}}


def withdraw(payload, records, policy, context):
    if context.get("role") not in {"editor", "publisher"}:
        raise ValueError("撤页需要手册编辑权限")
    manual = bounded(payload.get("manual"), "手册编号", 100)
    row = next((row for row in records if row["id"] == manual and row.get("kind") == "manual"), None)
    if not row:
        raise ValueError("待撤旧页不存在")
    return {"changes": [{**row, "withdrawn": True}], "response": {"withdrawn": manual}}


def apply(command, payload, records, policy, context):
    if command == "remember_answer":
        return remember(payload, records, policy, context)
    if command == "withdraw_manual":
        return withdraw(payload, records, policy, context)
    raise ValueError("未知手册操作")
