from unittest import TestCase

from app.domain.contracts import POLICY, RECORDS
from app.domain.engine import evaluate
from app.domain.workflow import apply

CONTEXT = {"actor": "demo-viewer", "role": "viewer", "generation": 1, "revision": 1}


class DomainTests(TestCase):
    def result(self, query, records=RECORDS, policy=POLICY):
        return evaluate(query, records, policy, CONTEXT)

    def test_published_change_affects_lookup(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        outcome = apply('publish_feature', {'recording': 'AC-502', 'revision': 1, 'features': {'schema': 2, 'unit': 'Pa_rms', 'rms': 0.1, 'coverage': 0.95, 'band_hz': [50, 500], 'weighting': 'Z', 'calibrated_days_ago': 5}, 'measurement_ref': 'CAL-H07-15'}, RECORDS, POLICY, CONTEXT)
        updated = {row["id"]: row for row in RECORDS}
        for row in outcome.get("changes", []):
            if row.get("withdrawn"):
                updated.pop(row["id"], None)
            else:
                updated[row["id"]] = row
        before = self.result(query)["items"]
        after = self.result(query, list(updated.values()), outcome.get("policy", POLICY))["items"]
        first = lambda rows: rows[0]["id"] if rows else None
        self.assertEqual(first(after), 'AC-502')
        self.assertNotEqual(first(before), first(after))

    def test_legacy_unit_conversion(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(result["items"][0]["level_db_re_1uPa"], 80.0)

    def test_legacy_coverage_from_duration(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(result["items"][0]["coverage"], 0.9)

    def test_bad_unit_and_low_coverage_need_review(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(len(result["needs_review"]), 2)

    def test_new_schema_supported(self):
        query = {'tide': 'flood', 'band_hz': [50, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(result["items"][0]["source_schema"], 'schema-2')

    def test_strict_band_compatibility(self):
        query = {'tide': 'ebb', 'band_hz': [30, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(result["status"], 'await_measurement')

    def test_no_tide_fallback_to_wrong_segment(self):
        query = {'tide': 'slack', 'band_hz': [50, 500], 'target_db': 100}
        result = self.result(query)
        self.assertEqual(result["items"], [])

    def test_target_not_boolean(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': True}
        with self.assertRaises(ValueError):
            self.result(query)

    def test_reject_inverse_band(self):
        query = {'tide': 'ebb', 'band_hz': [500, 50], 'target_db': 100}
        with self.assertRaises(ValueError):
            self.result(query)

    def test_stale_feature_revision(self):
        with self.assertRaisesRegex(ValueError, '换版'):
            apply('publish_feature', {'recording': 'AC-502', 'revision': 2, 'features': {'schema': 2, 'unit': 'Pa_rms', 'rms': 0.1, 'coverage': 0.95, 'band_hz': [50, 500], 'weighting': 'Z', 'calibrated_days_ago': 5}, 'measurement_ref': 'CAL-H07-15'}, RECORDS, POLICY, CONTEXT)

    def test_wrong_weighting_rejected(self):
        with self.assertRaisesRegex(ValueError, '加权'):
            apply('publish_feature', {'recording': 'AC-502', 'revision': 1, 'features': {'schema': 2, 'unit': 'Pa_rms', 'rms': 0.1, 'coverage': 0.3, 'band_hz': [50, 500], 'weighting': 'A', 'calibrated_days_ago': 5}, 'measurement_ref': 'CAL-H07-15'}, RECORDS, POLICY, CONTEXT)

    def test_withheld_recording_has_no_unsafe_fallback(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        outcome = apply('hold_recording', {'recording': 'AC-501', 'revision': 1, 'reason': 'calibration check'}, RECORDS, POLICY, CONTEXT)
        changed = outcome['changes'][0]
        records = [changed if row['id'] == changed['id'] else row for row in RECORDS]
        result = self.result(query, records)
        self.assertEqual(result['status'], 'await_measurement')
        self.assertEqual(result['items'], [])

    def test_schema_boolean_is_not_legacy_version(self):
        query = {'tide': 'ebb', 'band_hz': [50, 500], 'target_db': 100}
        malformed = {**RECORDS[0], 'id': 'UNVERIFIED', 'features': {**RECORDS[0]['features'], 'schema': True}}
        result = self.result(query, [*RECORDS, malformed])
        self.assertIn('UNVERIFIED', [row['id'] for row in result['needs_review']])
        self.assertEqual(result['items'][0]['id'], 'AC-501')
