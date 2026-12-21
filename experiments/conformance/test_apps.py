"""Implementation smoke tests, not the conformance oracle.

Application conformance is decided separately by the executable Quint contracts.
These tests check the production entrypoint and basic storage ownership/lifetimes.
"""

import unittest
from unittest.mock import patch

from apps import BankBatch, RefWriter, TransactionalStore, create_program
from boundary import Runtime


class ProductionSmokeTests(unittest.TestCase):
    def test_normal_programs_have_no_mutant_branch_selection(self):
        for application, expected in (("dml", RefWriter), ("bank", BankBatch)):
            app = create_program(application).runtime.components["app"]
            self.assertIs(type(app), expected)
            self.assertFalse(hasattr(app, "fault"))

    def test_production_calls_do_not_need_state_observation_or_quint(self):
        stories = {
            "dml": [
                {"op": "begin", "name": "", "target": ""},
                {"op": "set_ref", "name": "main", "target": "C"},
                {"op": "set_ref", "name": "missing", "target": "C"},
                {"op": "commit", "name": "", "target": ""},
            ],
            "bank": [
                {"op": "begin", "source": "", "target": "", "amount": 0},
                {"op": "pay", "source": "alice", "target": "bob", "amount": 30},
                {"op": "pay", "source": "alice", "target": "bob", "amount": 200},
                {"op": "commit", "source": "", "target": "", "amount": 0},
            ],
        }
        programs = {}
        with patch.object(Runtime, "snapshot", side_effect=AssertionError("observed")):
            for application, requests in stories.items():
                program = create_program(application)
                results = [program.call(request) for request in requests]
                self.assertEqual(results[0], {"ok": True, "code": "begun"})
                self.assertEqual(results[1], {"ok": True, "code": "staged"})
                self.assertFalse(results[2]["ok"])
                self.assertEqual(results[3]["ok"], application == "bank")
                programs[application] = program
        self.assertEqual(
            programs["dml"].runtime.components["store"].state["published"],
            [{"key": "main", "value": "B"}],
        )
        self.assertEqual(
            programs["bank"].runtime.components["store"].state["published"],
            [{"key": "alice", "value": 70}, {"key": "bob", "value": 30}],
        )

    def test_store_initial_values_are_owned_and_staging_is_not_published(self):
        initial = [{"key": "account", "value": 100}]
        store = TransactionalStore(initial)
        runtime = Runtime({"store": store}, {})
        initial[0]["value"] = 999
        runtime.call("store", {"op": "begin"})
        runtime.call("store", {"op": "write", "key": "account", "value": 70})
        self.assertEqual(store.state["published"][0]["value"], 100)
        self.assertEqual(store.state["staged"][0]["value"], 70)
        runtime.call("store", {"op": "abort"})
        self.assertEqual(store.state["published"][0]["value"], 100)
        self.assertEqual(store.state["staged"], [])
        self.assertFalse(store.state["active"])

    def test_snapshot_is_not_an_authoritative_shadow(self):
        for application in ("dml", "bank"):
            program = create_program(application)
            observed = program.snapshot()
            observed["store"]["published"][0]["value"] = "invalid external edit"
            self.assertNotEqual(
                program.runtime.components["store"].state["published"][0]["value"],
                "invalid external edit",
            )
            # Actual authoritative state mutations are visible without translation.
            program.runtime.components["store"].state["active"] = True
            self.assertTrue(program.snapshot()["store"]["active"])

    def test_unknown_operation_is_an_ordinary_rejection(self):
        for application in ("dml", "bank"):
            program = create_program(application)
            before = program.snapshot()
            self.assertEqual(
                program.call({"op": "unknown"}),
                {"ok": False, "code": "unknown_operation"},
            )
            self.assertEqual(program.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
