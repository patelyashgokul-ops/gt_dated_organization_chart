from odoo import Command
from odoo.exceptions import UserError, ValidationError

from .common import PlanningCase


class TestValidation(PlanningCase):
    def test_cycles(self):
        """T22-25, T31"""
        self.change("Amit", "Ravi")
        self.change("Ravi", "Neha", self.later)
        self.change("Neha", "Amit", self.later)
        for day, names in [(self.day, {"Amit", "Ravi"}), (self.later, {"Amit", "Ravi", "Neha"})]:
            finding, = self.plan.get_projection(day)["findings"]
            self.assertEqual(finding["code"], "CIRCULAR_REPORTING")
            self.assertEqual(set(finding["labels"]), names)
        self.change("Amit", "Raj", self.later)
        self.assertFalse(self.plan.get_projection(self.later)["findings"])
        with self.assertRaises(ValidationError):
            self.plan.action_review()

    def test_batch(self):
        """T19-20, T30"""
        with self.assertRaises(UserError):
            self.plan.action_review()
        self.change("Amit", "Ravi")
        self.change("Ravi", None)
        self.plan.write({"allowed_root_ids": [Command.link(self.ids["Ravi"])]})
        self.assertEqual(len(self.plan.get_projection(self.day)["root_ids"]), 2)
        self.plan.action_review()

    def test_unavailable(self):
        """T26-27"""
        self.people["Priya"].parent_id = self.inactive
        self.people["Karan"].parent_id = self.outside
        plan = self.capture()
        affected = plan.snapshot_ids.filtered(lambda s: s.manager_reference_status == "unavailable")
        self.assertEqual(len(affected), 2)
        plan.allowed_root_ids |= affected
        self.assertFalse(any(affected.mapped("baseline_manager_key")))
        self.assertFalse(any(affected.mapped("manager_name")))
        self.assertEqual([f["code"] for f in plan.get_projection(plan.baseline_date)["findings"]],
                         ["MANAGER_UNAVAILABLE"] * 2)
        raj = plan.snapshot_ids.filtered(lambda s: s.employee_name == "Raj")
        plan.write({"change_ids": [Command.create({"employee_snapshot_id": s.id,
                    "new_manager_snapshot_id": raj.id, "effective_date": self.day}) for s in affected]})
        plan.action_review()
