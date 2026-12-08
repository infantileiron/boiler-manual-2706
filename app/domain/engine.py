import re
from hashlib import sha256
import json
import unicodedata


PHRASES = {"集毛盒": "绒屑盒", "洗衣液": "洗涤剂", "滤网": "过滤网"}
FOLLOWUPS = ("该页", "这一步", "上面", "那里", "该处", "这一项")
ASCII = re.compile(r"[a-z0-9]{2,}")
CJK = re.compile(r"[\u3400-\u9fff]+")


def bounded(value, label, maximum):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{label}长度须为 1–{maximum} 字")
    return value.strip()


def principal(context):
    return bounded(context.get("actor", "demo-viewer"), "操作人", 100)


def normalize(text):
    output = unicodedata.normalize("NFKC", text).casefold()
    for raw, normalized in PHRASES.items():
        output = output.replace(raw, normalized)
    return output


def terms(text):
    text = normalize(text)
    tokens = set(ASCII.findall(text))
    for segment in CJK.findall(text):
        tokens.update(segment[index:index + 2] for index in range(len(segment) - 1))
    return tokens


def _authorized(manual, actor, branch):
    return manual.get("kind") == "manual" and not manual.get("withdrawn") and (
        manual["branch"] == branch and actor in manual["operators"]
    )


def visible_manuals(records, actor, branch):
    return {row["id"]: row for row in records if _authorized(row, actor, branch)}


def manual_snapshot(visible, context):
    documents = [visible[key] for key in sorted(visible)]
    material = json.dumps(documents, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return [context.get("revision", 0), sha256(material.encode()).hexdigest()]


def _citation(manual, score, matched):
    return {
        "id": manual["id"], "title": manual["title"], "section": manual["section"],
        "page": manual["page"], "edition": manual["edition"],
        "text": manual["text"], "score": score, "matched_terms": sorted(matched),
    }


def _reply(reason, items=None):
    return {"items": items or [], "abstention": reason}


def _followup(query, records, visible, branch, actor, context):
    cursor = query.get("previous_turn")
    if cursor is None:
        return None, None
    cursor = bounded(cursor, "对话承接标识", 100)
    reference = next((row for row in records if row["id"] == cursor and row.get("kind") == "turn"), None)
    if not reference or reference["actor"] != actor or reference["branch"] != branch:
        return None, "unavailable_previous_turn"
    if reference["snapshot"] != manual_snapshot(visible, context) or reference["manual"] not in visible:
        return None, "stale_previous_turn"
    return reference, None


def evaluate(query, records, policy, context):
    branch = bounded(query.get("branch"), "直营网点", 50)
    text = normalize(bounded(query.get("text"), "问题", 300))
    actor = principal(context)
    cutoff = policy.get("cutoff")
    if type(cutoff) is not int or not 1 <= cutoff <= 20 or type(policy.get("enabled")) is not bool:
        raise ValueError("手册检索策略配置无效")
    if not policy["enabled"]:
        return _reply("retrieval_disabled")
    if branch not in policy["principals"].get(actor, ()):
        return _reply("access_or_evidence_unavailable")
    visible = visible_manuals(records, actor, branch)
    previous, invalid = _followup(query, records, visible, branch, actor, context)
    if invalid:
        return _reply(invalid)
    opening = query.get("previous_turn") is not None and any(marker in text for marker in FOLLOWUPS)
    query_terms = terms(text)
    ranked = []
    for row in visible.values():
        tag_matches = {tag for tag in row["tags"] if normalize(tag) in text}
        evidence = query_terms.intersection(terms(row["section"] + " " + row["text"]))
        score = 3 * len(tag_matches) + min(len(evidence), 6)
        if opening and previous and previous["manual"] == row["id"]:
            score += max(cutoff, 4)
        if score >= cutoff:
            ranked.append((-score, row["id"], _citation(row, score, tag_matches)))
    if not ranked:
        return _reply("access_or_evidence_unavailable")
    ordered = [item for _, _, item in sorted(ranked)[:3]]
    return _reply(None, ordered)
