import tempfile
import unittest
from pathlib import Path

from workflow import record_decision, run_workflow


class WorkflowTests(unittest.TestCase):
    def test_outage_is_high_priority_and_draft_waits_for_human(self):
        state = run_workflow("Urgent, our service is down and users cannot log in.")
        self.assertEqual(state.category, "account")
        self.assertEqual(state.priority, "high")
        self.assertIn("awaiting human approval", state.steps[-1]["result"])

    def test_sensitive_data_changes_the_draft(self):
        state = run_workflow("My password is abc123, help me sign in.")
        self.assertIn("possible_sensitive_information", state.flags)
        self.assertIn("remove passwords", state.draft)

    def test_decision_is_saved_without_request_text(self):
        state = run_workflow("Please explain my invoice.")
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "decisions.sqlite3"
            record_decision(db, state, "approved")
            import sqlite3
            with sqlite3.connect(db) as connection:
                row = connection.execute("SELECT decision, request_hash FROM decisions").fetchone()
            self.assertEqual(row[0], "approved")
            self.assertNotIn(state.request, row[1])

    def test_invalid_decision_is_rejected(self):
        with self.assertRaises(ValueError):
            record_decision(Path("unused.sqlite3"), run_workflow("hello"), "sent")

    def test_refund_request_uses_published_policy_without_promising_refund(self):
        state = run_workflow("Please cancel my booking and give me a refund.")
        self.assertEqual(state.category, "billing")
        self.assertIn("24 hours", state.policy)
        self.assertIn("Staff verify", state.draft)

    def test_unsafe_bike_is_escalated_with_repair_policy(self):
        state = run_workflow("The brakes on my rental bike feel unsafe.")
        self.assertEqual(state.category, "repair")
        self.assertEqual(state.priority, "high")
        self.assertIn("Stop riding", state.draft)


if __name__ == "__main__":
    unittest.main()
