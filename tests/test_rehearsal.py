import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.access import Actor
from app.domain.booklet import good_tape, load as load_booklet, question, unreadable_tape
from app.domain.commission import plan as commission_plan
from app.domain.contracts import POLICY
from app.errors import BusinessError, Conflict, Forbidden
from app.search import validate_examples
from tests.support import CatalogCase, EDITOR, PREVIEWER, PUBLISHER

INHOUSE = {"station": "in-house", "cost": 800,
           "resolves": {"door": ["flood"], "midday": ["flood"]}}
OUTSIDE = {"station": "outside", "cost": 900,
           "resolves": {"door": [], "midday": ["flood", "ebb"]}}


class TriageTests(CatalogCase):
    def setUp(self):
        super().setUp()
        self.seed()

    def report(self, booklet):
        return self.catalog.rehearsal(PREVIEWER, {"booklet": booklet})

    def test_handover_booklet_splits_verified_failed_and_pending(self):
        report = self.report("handover")
        # 32 涨潮（31 对 + 1 道选错）、16 平潮确认无片、16 退潮待复测。
        self.assertEqual(report["total"], 64)
        self.assertEqual(report["matched"], 47)
        self.assertEqual(report["passed"], 47)
        self.assertEqual(report["failed"], 1)
        self.assertEqual(report["pending"], 16)
        self.assertEqual(report["blocking"], 17)
        # 未定题仍留在全册题数里，通过数只数已核实答对的。
        self.assertEqual(report["passed"] + report["failed"] + report["pending"], report["total"])
        self.assertEqual(report["failed_questions"], ["FLD-32"])
        self.assertEqual(report["pending_questions"], [f"EBB-{i:02d}" for i in range(1, 17)])
        failed_case = next(case for case in report["cases"] if case["question"] == "FLD-32")
        self.assertEqual(failed_case["status"], "fail")
        self.assertFalse(failed_case["pass"])
        # 答错而不是待复测，因此不占用复测名额。
        self.assertNotIn("FLD-32", report["pending_questions"])

    def test_empty_expectation_needs_matching_unreadable_tape_to_be_pending(self):
        cases, records = load_booklet("handover")
        slack = next(case for case in cases if case["question"] == "SLK-01")
        ebb = next(case for case in cases if case["question"] == "EBB-01")
        report = validate_examples(records, POLICY, PREVIEWER, [slack, ebb],
                                   {"revision": 1, "generation": 1})
        statuses = {case["question"]: case["status"] for case in report["cases"]}
        # 平潮库里没有母带：确认无片，答对；退潮有不可读母带：待复测。
        self.assertEqual(statuses["SLK-01"], "pass")
        self.assertEqual(statuses["EBB-01"], "pending")
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["total"], 2)
        self.assertEqual(report["pending_questions"], ["EBB-01"])

    def test_wrong_first_segment_is_fail_even_when_answer_is_judgeable(self):
        records = [good_tape("A-T1", "flood", 1, 100), good_tape("A-T2", "flood", 2, 110)]
        cases = [question("Q1", "flood", "A-T2", 1, 100),
                 question("Q2", "flood", "A-T1", 1, 100)]
        report = validate_examples(records, POLICY, PREVIEWER, cases,
                                   {"revision": 1, "generation": 1})
        by_id = {case["question"]: case for case in report["cases"]}
        self.assertEqual(by_id["Q1"]["status"], "fail")
        self.assertEqual(by_id["Q1"]["actual"], "A-T1")
        self.assertEqual(by_id["Q2"]["status"], "pass")
        self.assertEqual(report["pending"], 0)
        self.assertEqual(report["failed_questions"], ["Q1"])

    def test_opening_booklet_has_48_verified_and_16_waiting_on_tapes(self):
        report = self.report("opening")
        self.assertEqual((report["total"], report["passed"], report["failed"], report["pending"]),
                         (64, 48, 0, 16))
        self.assertEqual(len(report["pending_questions"]), 16)

    def test_withdrawing_a_pending_tape_removes_question_from_remeasurement_list(self):
        before = self.report("handover")
        self.assertEqual(before["pending"], 16)
        # 交接期间撤回一盘待测母带：同一份馆藏里通过数与待复测题号一起变。
        cases, records = load_booklet("handover")
        reduced = [row for row in records if row["id"] != "EBB-T07"]
        after = validate_examples(reduced, POLICY, PREVIEWER, cases,
                                  {"revision": 1, "generation": 1})
        self.assertEqual(after["pending"], 15)
        self.assertEqual(len(after["pending_questions"]), 15)
        self.assertNotIn("EBB-07", after["pending_questions"])
        # 撤回后该题不再有同潮位母带，按确认无片处理为答对，通过数同步增加，题数不变。
        self.assertEqual(after["matched"], before["matched"] + 1)
        self.assertEqual(after["total"], 64)

    def test_three_workers_see_one_snapshot_and_finish_under_120ms_p95(self):
        workers = 3
        gate = Barrier(workers)

        def rehearse(_):
            gate.wait(timeout=5)
            start = time.perf_counter()
            report = self.catalog.rehearsal(PREVIEWER, {"booklet": "handover"})
            return report, (time.perf_counter() - start) * 1000

        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(rehearse, range(workers)))
        reports, latencies = zip(*results)
        self.assertTrue(all(report["matched"] == 47 and report["pending"] == 16 for report in reports))
        ordered = sorted(latencies)
        p95 = ordered[min(workers - 1, round(0.95 * workers) - 1)]
        self.assertLess(p95, 120.0)

    def test_preview_permission_gates_rehearsal_and_commission(self):
        viewer = Actor("night-viewer", "viewer")
        with self.assertRaises(Forbidden):
            self.catalog.rehearsal(viewer, {"booklet": "handover"})
        with self.assertRaises(Forbidden):
            self.catalog.commission(viewer, {"booklet": "opening", "bids": [INHOUSE, OUTSIDE]})
        # editor 有 preview 权限，可以预演和拟委托意见。
        report = self.catalog.rehearsal(EDITOR, {"booklet": "handover"})
        self.assertEqual(report["total"], 64)

    def test_unknown_booklet_is_rejected(self):
        with self.assertRaises(BusinessError):
            self.catalog.rehearsal(PREVIEWER, {"booklet": "missing"})


class PublishGateTests(CatalogCase):
    def test_pending_and_failed_cases_block_full_pass_release(self):
        from app.domain.contracts import RECORDS
        generation = self.seed()
        cases, records = load_booklet("handover")
        with self.catalog.store.transaction(write=True) as db:
            from app.inventory import ingest
            from app.release_checks import publish as publish_check
            # 撤回种子馆藏并导入本册母带，使草稿快照与题目一致。
            events = [{"id": row["id"], "sequence": 2, "withdrawn": True} for row in RECORDS]
            events += [{"id": row["id"], "sequence": 1, "record": row} for row in records]
            ingest(db, events)
            try:
                publish_check(db, PUBLISHER, {"revision": 1, "expected_generation": generation,
                                              "require_match": True, "examples": cases})
            except Conflict as error:
                details = error.details
            else:  # pragma: no cover
                self.fail("pending cases must block a full-pass release")
        self.assertEqual(details["matched"], 47)
        self.assertEqual(details["total"], 64)
        self.assertEqual(details["pending"], 16)
        self.assertEqual(details["failed"], 1)
        self.assertEqual(details["pending_questions"], [f"EBB-{i:02d}" for i in range(1, 17)])
        self.assertEqual(details["failed_questions"], ["FLD-32"])
        # 驳回后旧版目录仍然在线。
        self.assertEqual(self.catalog.status()["generation"], generation)

    def test_all_pass_booklet_releases_and_replay_does_not_create_another_generation(self):
        from app.domain.contracts import RECORDS
        generation = self.seed()
        cases, records = load_booklet("opening")
        # 只保留已核实的 48 道平潮题，全部答对，可全册通过。
        verified = [case for case in cases if case["question"].startswith("SL2")]
        slack_records = [row for row in records if row["id"].startswith("SL2")]
        with self.catalog.store.transaction(write=True) as db:
            from app.inventory import ingest
            from app.release_checks import publish as publish_check
            ingest(db, [{"id": row["id"], "sequence": 2, "withdrawn": True} for row in RECORDS])
            ingest(db, [{"id": row["id"], "sequence": 1, "record": row} for row in slack_records])
            first = publish_check(db, PUBLISHER,
                                  {"revision": 1, "expected_generation": generation,
                                   "require_match": True, "examples": verified})
            # 断线重试：同一笔请求在发版后用新 generation 重放，不产生第二代。
            replay = publish_check(db, PUBLISHER,
                                   {"revision": 1, "expected_generation": first["generation"],
                                    "require_match": True, "examples": verified})
        self.assertGreater(first["generation"], generation)
        self.assertEqual(replay["generation"], first["generation"])


class CommissionTests(CatalogCase):
    def setUp(self):
        super().setUp()
        self.seed()
        self.cases, _ = load_booklet("opening")

    def test_awards_in_house_to_lock_flood_program_at_door(self):
        opinion = commission_plan(self.cases, [INHOUSE, OUTSIDE])
        self.assertEqual(opinion["award"], "in-house")
        self.assertEqual(opinion["door"]["flood"], ["FL2-01", "FL2-02", "FL2-03", "FL2-04"])
        self.assertEqual(opinion["door"]["ebb"], [])
        self.assertEqual(opinion["door"]["count"], 4)
        # 午后只判明 4 道涨潮，12 道退潮仍悬着。
        self.assertEqual(opinion["midday"]["resolved"]["count"], 4)
        self.assertEqual(opinion["midday"]["hanging"], 12)
        self.assertEqual(opinion["pending_total"], 16)
        outside = next(option for option in opinion["options"] if option["station"] == "outside")
        self.assertEqual((outside["door_goal"], outside["hanging_at_midday"]), (0, 0))

    def test_outside_station_clears_everything_by_midday_but_nothing_at_door(self):
        opinion = self.catalog.commission(PUBLISHER,
                                          {"booklet": "opening", "bids": [OUTSIDE, INHOUSE]})
        outside = next(option for option in opinion["options"] if option["station"] == "outside")
        self.assertEqual(outside["door_resolved"]["count"], 0)
        self.assertEqual(outside["midday_resolved"]["count"], 16)
        self.assertEqual(outside["hanging_at_midday"], 0)
        # 开门涨潮定案目标更优先，即便外站午后清零仍不选它。
        self.assertEqual(opinion["award"], "in-house")

    def test_equal_goals_break_tie_by_cost(self):
        cheap = {"station": "budget-station", "cost": 500,
                 "resolves": {"door": ["flood"], "midday": ["flood"]}}
        opinion = commission_plan(self.cases, [INHOUSE, cheap])
        self.assertEqual(opinion["award"], "budget-station")
        self.assertTrue(opinion["goals_tied"])

    def test_commission_does_not_pre_score_pending_questions(self):
        before = self.catalog.rehearsal(PREVIEWER, {"booklet": "opening"})
        self.catalog.commission(PUBLISHER, {"booklet": "opening", "bids": [INHOUSE, OUTSIDE]})
        after = self.catalog.rehearsal(PREVIEWER, {"booklet": "opening"})
        # 委托只是安排复测，读数回来前 16 道题依旧待复测，不预给通过。
        self.assertEqual(after["pending"], 16)
        self.assertEqual(after["matched"], before["matched"])

    def test_bid_validation_requires_two_offers(self):
        with self.assertRaises(BusinessError):
            commission_plan(self.cases, [INHOUSE])
        with self.assertRaises(BusinessError):
            commission_plan(self.cases, [INHOUSE, {**OUTSIDE, "resolves": {"door": ["flood"]}}])
        with self.assertRaises(BusinessError):
            commission_plan(self.cases, [INHOUSE, {**OUTSIDE, "cost": -1}])
        with self.assertRaises(BusinessError):
            commission_plan(self.cases, [INHOUSE, {**OUTSIDE, "resolves":
                                                   {"door": ["storm"], "midday": []}}])

    def test_unreadable_tape_carries_review_reason(self):
        records = [unreadable_tape("EBB-T1", "ebb", 1)]
        report = validate_examples(records, POLICY, PREVIEWER,
                                   [question("EBB-01", "ebb", None, 1, 100)],
                                   {"revision": 1, "generation": 1})
        case = report["cases"][0]
        self.assertEqual(case["status"], "pending")
        self.assertEqual(case["review_ids"], ["EBB-T1"])
        self.assertIsNone(case["actual"])
        self.assertIsNone(case["expected"])
