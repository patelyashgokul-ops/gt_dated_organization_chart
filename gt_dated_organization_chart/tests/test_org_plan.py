import json

from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form

from .common import PlanningCase


class TestPlan(PlanningCase):
    def test_capture(self):
        """T02-08, T55"""
        with Form(self.Plan) as form:
            form.name = "Native form"
        plan = form.record
        with self.assertRaises(UserError):
            plan.get_projection(self.day)
        plan.action_capture_baseline()
        self.assertEqual(set(plan.snapshot_ids.mapped("employee_name")), set(self.people))
        self.assertEqual(plan.baseline_captured_by, self.admin)
        self.assertTrue(plan.baseline_timezone)
        line = plan.snapshot_ids.filtered(lambda s: s.employee_name == "Priya")
        self.assertEqual(line.baseline_manager_key, self.people["Amit"].id)
        self.assertEqual(line.job_title, "Developer")
        with self.assertRaises(UserError):
            plan.action_capture_baseline()
        with self.assertRaises(AccessError):
            line.browse().create({"plan_id": plan.id})
        for vals in ({"plan_id": self.plan.id}, {"employee_name": "Forged"}):
            with self.assertRaises(AccessError):
                line.write(vals)
        with self.assertRaises(AccessError):
            line.unlink()
        with self.assertRaises(ValidationError):
            plan.with_user(self.multi).with_context(allowed_company_ids=[self.a.id, self.b.id]).write(
                {"company_id": self.b.id})

    def test_native_lines(self):
        """T09 and T17 through the actual nested form fields."""
        with Form(self.plan) as form:
            with form.change_ids.new() as line:
                line.effective_date = self.day
                line.employee_snapshot_id = self.plan.snapshot_ids.browse(self.ids["Mehul"])
        self.assertEqual(len(self.plan.change_ids), 1)
        self.assertIsNone(self.plan.get_projection(self.day)["projected_managers"][self.ids["Mehul"]])

    def test_demo(self):
        """T09, T17-19, T21, T32, T38-41, T44-45"""
        original = self.managers()
        first = self.change("Priya", "Neha")
        self.change("Karan", "Neha")
        mehul = self.change("Mehul", None)
        vivek = self.change("Vivek", "Vivek")
        result = self.plan.get_projection(self.day.isoformat())
        json.dumps(result)
        self.assertEqual({f["code"]: f["labels"] for f in result["findings"]},
                         {"MISSING_MANAGER": ["Mehul"], "SELF_REPORTING": ["Vivek"]})
        self.assertEqual(result["direct_reports_before"][self.ids["Amit"]], 3)
        self.assertEqual(result["direct_reports_after"][self.ids["Amit"]], 1)
        for name in ("Priya", "Karan"):
            self.assertEqual(result["projected_managers"][self.ids[name]], self.ids["Neha"])
        self.assertIsNone(result["projected_managers"][self.ids["Mehul"]])
        self.assertEqual(self.managers(), original)
        with self.assertRaises(ValidationError):
            self.plan.action_review()
        mehul.new_manager_snapshot_id = self.ids["Amit"]
        vivek.new_manager_snapshot_id = self.ids["Raj"]
        self.assertEqual(self.plan.action_validate()["params"]["type"], "success")
        self.plan.action_review()
        self.assertEqual(self.plan.reviewed_by, self.admin)
        self.assertTrue(self.plan.reviewed_at)
        self.assertEqual(self.plan.state, "reviewed")
        for operation in (lambda: self.plan.write({"notes": "late"}), first.unlink,
                          lambda: first.write({"reason": "late"}), lambda: self.change("Ravi", None),
                          lambda: self.plan.write({"allowed_root_ids": [Command.clear()]})):
            with self.assertRaises(UserError):
                operation()
        self.plan.action_archive_plan()
        self.assertEqual(self.plan.state, "archived")
        self.assertEqual(len(self.plan.change_ids), 4)
        with self.assertRaises(UserError):
            first.unlink()
        self.env.invalidate_all()
        self.assertEqual(self.managers(), original)

    def test_drift(self):
        """T33-37"""
        self.change("Ravi", "Neha")
        self.people["Priya"].write({"name": "Renamed"})
        self.assertFalse(self.plan.get_drift()["stale"])
        self.people["Priya"].parent_id = self.people["Neha"]
        result = self.plan.get_projection(self.day)
        self.assertEqual(result["drift"]["manager_changes"], 1)
        self.assertEqual(result["projected_managers"][self.ids["Priya"]], self.ids["Amit"])
        with self.assertRaises(UserError):
            self.plan.action_review()
        self.people["Karan"].action_archive()
        self.people["Ravi"].unlink()
        self.inactive.action_unarchive()
        self.assertEqual(self.plan.get_drift()["added"], 1)
        self.assertEqual(self.plan.get_drift()["removed"], 2)
        self.assertEqual(len(self.plan.snapshot_ids), 8)

    def test_department(self):
        """T55 Standard department propagation and archive cleanup remain active."""
        dept = self.env["hr.department"].with_company(self.a).create(
            {"name": "Product", "manager_id": self.people["Amit"].id})
        self.people["Ravi"].department_id = dept
        dept.manager_id = self.people["Neha"]
        self.assertEqual(self.people["Ravi"].parent_id, self.people["Neha"])
        self.people["Neha"].action_archive()
        self.assertFalse(self.people["Ravi"].parent_id)
        self.assertTrue(self.plan.get_drift()["stale"])
