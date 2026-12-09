import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.access import Actor
from app.errors import BusinessError, Conflict, Forbidden, Missing
from app.schema import VERSION
from app.service import CatalogService
from tests.support import CatalogCase, PUBLISHER, VIEWER

VIEW = Actor("desk-viewer", "viewer")
RIVER, EAST = "binhe", "tadong"


def lookup(identity, branch, consulted, generation=None):
    entry = {"id": identity, "branch": branch, "consulted_at": consulted}
    if generation is not None:
        entry["generation"] = generation
    return entry


def receipt(identity, completed, received):
    return {"lookup_id": identity, "completed": completed, "received_at": received}


class ReportTests(CatalogCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def load(self, rows, kind, key=None):
        payload = {"lookups": rows} if kind == "lookups" else {"receipts": rows}
        if kind == "lookups":
            return self.catalog.register_lookups(VIEW, payload)
        return self.catalog.register_receipts(VIEW, payload, key or f"key-{kind}-{time.time_ns()}")

    def fill_month(self, month, river_n, east_n, river_done, east_done, receipt_day=15):
        rows = []
        for index in range(river_n):
            rows.append(lookup(f"{month}-river-{index}", RIVER, f"{month}-05T08:00"))
        for index in range(east_n):
            rows.append(lookup(f"{month}-east-{index}", EAST, f"{month}-06T08:00"))
        self.load(rows, "lookups")
        receipts = []
        for index in range(river_n):
            receipts.append(receipt(f"{month}-river-{index}", index < river_done,
                                    f"{month}-{receipt_day:02d}T10:00"))
        for index in range(east_n):
            receipts.append(receipt(f"{month}-east-{index}", index < east_done,
                                    f"{month}-{receipt_day:02d}T10:00"))
        self.load(receipts, "receipts", key=f"fill-{month}")

    def test_simpson_paradox_distinguishes_structure_from_branch_decline(self):
        # August: 900 river (95%), 100 east (30%). September: 600 river (95%), 200 east (30%).
        self.fill_month("2026-08", 900, 100, 855, 30)
        self.fill_month("2026-09", 600, 200, 570, 60)
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")

        branches = {block["branch"]: block for block in report["branches"]}
        self.assertEqual(branches[RIVER]["lookups"], 600)
        self.assertEqual(branches[RIVER]["completed"], 570)
        self.assertEqual(branches[RIVER]["completion_rate"], 0.95)
        self.assertEqual(branches[RIVER]["verdict"], "steady")
        self.assertEqual(branches[EAST]["lookups"], 200)
        self.assertEqual(branches[EAST]["completed"], 60)
        self.assertEqual(branches[EAST]["completion_rate"], 0.30)
        self.assertEqual(branches[EAST]["verdict"], "steady")
        self.assertAlmostEqual(branches[RIVER]["lookup_share"], 0.75)
        self.assertAlmostEqual(branches[EAST]["lookup_share"], 0.25)
        self.assertEqual(branches[RIVER]["previous"]["completion_rate"], 0.95)
        self.assertEqual(branches[EAST]["previous"]["completion_rate"], 0.30)

        totals = report["totals"]
        self.assertEqual(totals["lookups"], 800)
        self.assertEqual(totals["completed"], 630)
        self.assertEqual(totals["completion_rate"], 0.7875)
        self.assertEqual(totals["previous"]["completion_rate"], 0.885)
        self.assertAlmostEqual(totals["rate_delta"], -0.0975)
        # 0.885 -> 0.7875 is a 9.75 percentage point drop, roughly the reported ~10 points.
        self.assertAlmostEqual(totals["rate_delta"] * 100, -9.75)

        attribution = report["rate_change_attribution"]
        self.assertTrue(attribution["reconciles"])
        self.assertAlmostEqual(attribution["structure_effect"], -0.0975)
        self.assertEqual(attribution["within_branch_effect"], 0.0)
        self.assertEqual(attribution["overall_delta"], totals["rate_delta"])
        self.assertEqual(report["verdict"]["code"], "structure_shift")
        self.assertTrue(all(check["ok"] for check in report["reconciliation"]["checks"]))

    def test_actual_branch_decline_is_flagged_even_when_total_drops_less(self):
        self.fill_month("2026-08", 500, 500, 475, 150)          # 0.95 and 0.30
        self.fill_month("2026-09", 500, 500, 400, 150)          # river drops to 0.80, east steady
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")
        branches = {block["branch"]: block for block in report["branches"]}
        self.assertEqual(branches[RIVER]["verdict"], "declined")
        self.assertEqual(branches[EAST]["verdict"], "steady")
        self.assertEqual(report["verdict"]["code"], "branch_decline")
        self.assertIn("滨河", report["verdict"]["message"])
        attribution = report["rate_change_attribution"]
        self.assertAlmostEqual(attribution["structure_effect"], 0.0)
        self.assertAlmostEqual(attribution["within_branch_effect"], -0.075)

    def test_late_receipt_counts_in_consultation_month_not_arrival_month(self):
        self.load([lookup("L1", RIVER, "2026-08-30T08:00"),
                   lookup("L2", EAST, "2026-08-31T08:00")], "lookups")
        # Receipts only arrive in October, after the August report month has closed.
        self.load([receipt("L1", True, "2026-10-02T09:00"),
                   receipt("L2", False, "2026-10-03T09:00")], "receipts", key="late-august")
        report = self.catalog.monthly_report(PUBLISHER, "2026-08")
        branches = {block["branch"]: block for block in report["branches"]}
        self.assertEqual(branches[RIVER]["completed"], 1)
        self.assertEqual(branches[RIVER]["completion_rate"], 1.0)
        self.assertEqual(branches[EAST]["completion_rate"], 0.0)
        self.assertEqual(branches[RIVER]["late_receipts"], 1)
        self.assertEqual(branches[EAST]["late_receipts"], 1)
        self.assertEqual(report["totals"]["completed"], 1)
        # The October report must not absorb August consultations or receipts.
        october = self.catalog.monthly_report(PUBLISHER, "2026-10")
        self.assertEqual(october["totals"]["lookups"], 0)
        self.assertIsNone(october["totals"]["completion_rate"])

    def test_retry_same_batch_deduplicates_even_concurrently_and_cannot_change_content(self):
        self.load([lookup("R1", RIVER, "2026-09-10T08:00")], "lookups")
        payload = {"receipts": [receipt("R1", True, "2026-09-11T08:00")]}
        first = self.catalog.register_receipts(VIEW, payload, "batch-1")
        self.assertEqual(first["recorded_count"], 1)
        # Replays read back the original response; the primary key still blocks a second insert.
        replay = self.catalog.register_receipts(VIEW, payload, "batch-1")
        self.assertEqual(replay, first)
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")
        self.assertEqual(report["totals"]["completed"], 1)
        with self.assertRaises(Conflict):
            self.catalog.register_receipts(
                VIEW, {"receipts": [receipt("R1", False, "2026-09-11T08:00")]}, "batch-1")

        workers = 5
        gate = Barrier(workers)

        def concurrent(_):
            gate.wait(timeout=5)
            return self.catalog.register_receipts(VIEW, payload, "shared-batch")

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(concurrent, range(workers)))
        # Every worker reads back the same first response; the primary key plus idempotency
        # record guarantee the business change lands exactly once.
        self.assertEqual(len({json.dumps(result, sort_keys=True) for result in results}), 1)
        with self.catalog.store.transaction() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM requests WHERE key='shared-batch'").fetchone()[0], 1)
        self.assertEqual(self.catalog.monthly_report(PUBLISHER, "2026-09")["totals"]["completed"], 1)

    def test_duplicate_lookup_registration_is_ignored(self):
        entry = lookup("DUP", RIVER, "2026-09-01T08:00")
        first = self.load([entry], "lookups")
        second = self.load([entry], "lookups")
        self.assertEqual(first["accepted"], ["DUP"])
        self.assertEqual(second["duplicates"], ["DUP"])
        self.assertEqual(self.catalog.monthly_report(PUBLISHER, "2026-09")["totals"]["lookups"], 1)

    def test_backfilled_receipt_keeps_the_manual_generation_of_the_lookup(self):
        first = self.seed()
        # A new manual edition goes live before the receipt comes back.
        staged = self.edit("stage", {"policy": {"principals": {}, "cutoff": 1, "enabled": True}}, "rev2")
        second = self.edit("publish",
                           {"revision": staged["revision"], "expected_generation": first}, "pub2")["generation"]
        self.assertGreater(second, first)
        self.load([lookup("V1", RIVER, "2026-09-01T08:00", generation=first)], "lookups")
        self.load([receipt("V1", True, "2026-10-01T08:00")], "receipts", key="v1-receipt")
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")
        river = next(block for block in report["branches"] if block["branch"] == RIVER)
        self.assertEqual(river["by_generation"],
                         [{"generation": first, "lookups": 1, "completed": 1, "completion_rate": 1.0}])
        with self.catalog.store.transaction() as db:
            row = db.execute("SELECT generation FROM receipts WHERE lookup_id='V1'").fetchone()
        self.assertEqual(row["generation"], first)

    def test_unknown_lookup_receipt_rolls_back_and_lookup_validation(self):
        with self.assertRaises(Missing):
            self.load([receipt("ghost", True, "2026-09-01T08:00")], "receipts", key="ghost")
        with self.assertRaises(BusinessError):
            self.load([lookup("bad id", RIVER, "2026-09-01T08:00")], "lookups")
        with self.assertRaises(BusinessError):
            self.load([lookup("B", "nope", "2026-09-01T08:00")], "lookups")
        with self.assertRaises(BusinessError):
            self.load([lookup("C", RIVER, "not-a-timestamp")], "lookups")

    def test_role_gates_report_and_writes(self):
        with self.assertRaises(Forbidden):
            self.catalog.monthly_report(VIEW, "2026-09")
        # viewer can register operational records, editor cannot read the audit-grade report.
        self.catalog.register_lookups(VIEW, {"lookups": [lookup("OK", RIVER, "2026-09-01T08:00")]})
        with self.assertRaises(Forbidden):
            self.catalog.monthly_report(Actor("e", "editor"), "2026-09")

    def test_reconciliation_counts_and_pending(self):
        self.load([lookup(f"P{i}", RIVER, "2026-09-01T08:00") for i in range(4)], "lookups")
        self.load([receipt("P0", True, "2026-09-02T08:00"),
                   receipt("P1", False, "2026-09-02T08:00")], "receipts", key="partial")
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")
        self.assertEqual(report["totals"]["lookups"], 4)
        self.assertEqual(report["totals"]["receipts"], 2)
        self.assertEqual(report["totals"]["pending"], 2)
        self.assertEqual(report["totals"]["completed"], 1)
        self.assertTrue(report["reconciliation"]["ok"])
        for check in report["reconciliation"]["checks"]:
            self.assertIn("ok", check)


class PerformanceTests(CatalogCase):
    def test_twenty_thousand_lookups_and_receipts_complete_quickly(self):
        self.seed()
        start = time.perf_counter()
        scale = 20_000
        batch = 1000
        for base in range(0, scale, batch):
            lookups = [lookup(f"Q{base + i}", RIVER if i % 2 else EAST, "2026-09-05T08:00")
                       for i in range(batch)]
            self.catalog.register_lookups(VIEW, {"lookups": lookups})
            receipts = [receipt(f"Q{base + i}", (base + i) % 5 != 0, "2026-09-20T08:00")
                        for i in range(batch)]
            self.catalog.register_receipts(VIEW, {"receipts": receipts}, f"perf-{base}")
        report = self.catalog.monthly_report(PUBLISHER, "2026-09")
        elapsed = time.perf_counter() - start
        self.assertEqual(report["totals"]["lookups"], scale)
        self.assertEqual(report["totals"]["receipts"], scale)
        self.assertEqual(report["totals"]["completed"], scale - scale // 5)
        self.assertTrue(report["reconciliation"]["ok"])
        self.assertLess(elapsed, 10.0, f"took {elapsed:.2f}s")


class MigrationTests(CatalogCase):
    def test_version_one_database_upgrades_without_data_loss(self):
        import sqlite3
        from pathlib import Path
        legacy_path = self.database.parent / "legacy.sqlite3"
        # Simulate a legacy database file written by schema version 1.
        legacy = sqlite3.connect(legacy_path)
        legacy.execute("PRAGMA user_version=1")
        legacy.execute("CREATE TABLE documents(id TEXT PRIMARY KEY, sequence INTEGER, body TEXT, withdrawn INTEGER)")
        legacy.execute("INSERT INTO documents VALUES ('old',1,'{}',0)")
        legacy.commit()
        legacy.close()

        migrated = CatalogService(Path(legacy_path))
        with migrated.store.transaction() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], VERSION)
            self.assertIsNotNone(db.execute("SELECT id FROM documents WHERE id='old'").fetchone())
            db.execute("INSERT INTO branches(code,name) VALUES ('x','测试店')")
        self.assertGreaterEqual(VERSION, 2)
