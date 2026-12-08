import unittest

from app.domain.contracts import DEMOS, OTHER_POLICY, POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.workflow import apply


class ManualRetrieval(unittest.TestCase):
    def test_examples(self):
        for query, expected in DEMOS:
            items = evaluate(query, RECORDS, POLICY, {})["items"]
            self.assertEqual(items[0]["id"] if items else None, expected)

    def test_cross_operator_source_restricted(self):
        items = evaluate({"branch": "滨河", "text": "洗衣液批号复核"}, RECORDS, POLICY, {})["items"]
        self.assertNotIn("CL-H-LEAD", [row["id"] for row in items])
        privileged = evaluate({"branch": "滨河", "text": "洗衣液批号复核"}, RECORDS, POLICY,
                              {"actor": "river-lead"})
        self.assertEqual(privileged["items"][0]["id"], "CL-H-LEAD")

    def test_source_reproduces_original_text(self):
        response = evaluate(DEMOS[0][0], RECORDS, POLICY, {})
        self.assertEqual(response["items"][0]["page"], 6)
        self.assertEqual(response["items"][0]["text"], RECORDS[0]["text"])

    def test_policy_can_revoke_branch(self):
        self.assertEqual(evaluate(DEMOS[0][0], RECORDS, OTHER_POLICY, {})["items"], [])

    def test_current_owned_follow_up(self):
        first = apply("remember_answer", {**DEMOS[0][0], "turn_ref": "abc"}, RECORDS, POLICY,
                      {"generation": 3, "revision": 1})
        cursor = first["response"]["turn_id"]
        followup = {"branch": "滨河", "text": "上面的内容呢", "previous_turn": cursor}
        rows = RECORDS + first["changes"]
        accepted = evaluate(followup, rows, POLICY, {"generation": 4, "revision": 1})
        self.assertEqual(accepted["items"][0]["id"], "CL-H-LINT")
        denied = evaluate(followup, rows, POLICY, {"actor": "river-lead", "generation": 4, "revision": 1})
        self.assertEqual(denied["abstention"], "unavailable_previous_turn")

    def test_policy_generation_invalidates_old_answer(self):
        first = apply("remember_answer", {**DEMOS[0][0], "turn_ref": "abc"}, RECORDS, POLICY, {})
        response = evaluate({"branch": "滨河", "text": "该页", "previous_turn": first["response"]["turn_id"]},
                            RECORDS + first["changes"], POLICY, {"generation": 2, "revision": 1})
        self.assertEqual(response["abstention"], "stale_previous_turn")

    def test_unrelated_turn_does_not_expire_manual_snapshot(self):
        first = apply("remember_answer", {**DEMOS[0][0], "turn_ref": "abc"}, RECORDS, POLICY,
                      {"generation": 7, "revision": 1})
        cursor = first["response"]["turn_id"]
        followup = {"branch": "滨河", "text": "该页", "previous_turn": cursor}
        rows = RECORDS + first["changes"]
        accepted = evaluate(followup, rows, POLICY, {"generation": 9, "revision": 1})
        self.assertEqual(accepted["items"][0]["id"], "CL-H-LINT")
        corrected = [dict(row, page=8) if row["id"] == "CL-H-LINT" else row for row in rows]
        stale = evaluate(followup, corrected, POLICY, {"generation": 10, "revision": 1})
        self.assertEqual(stale["abstention"], "stale_previous_turn")

    def test_withdrawal_permission(self):
        with self.assertRaises(ValueError):
            apply("withdraw_manual", {"manual": "CL-H-LINT"}, RECORDS, POLICY, {"role": "viewer"})
        changes = apply("withdraw_manual", {"manual": "CL-H-LINT"}, RECORDS, POLICY, {"role": "editor"})
        self.assertTrue(changes["changes"][0]["withdrawn"])
