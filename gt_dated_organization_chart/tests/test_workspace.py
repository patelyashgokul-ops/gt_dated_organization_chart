from odoo.exceptions import AccessError, UserError

from .common import PlanningCase


class TestWorkspace(PlanningCase):
    def test_contract(self):
        plan = self.plan
        self.assertEqual(plan.action_open_chart()["params"], {"plan_id": plan.id})
        self.assertFalse(self.Plan.create({"name": "New"}).get_workspace()["baseline_date"])
        self.assertEqual(plan.get_workspace()["preview_date"], plan.baseline_date.isoformat())
        self.change("Vivek", "Vivek")
        self.change("Amit", "Neha")
        self.change("Neha", "Amit")
        data = plan.get_workspace()
        self.assertEqual(data["preview_date"], self.day.isoformat())
        self.assertEqual(data["summary"]["affected"], 3)
        self.assertEqual(data["direct_reports_after"][self.ids["Vivek"]], 0)
        self.assertEqual(data["direct_reports_after"][self.ids["Amit"]], 3)
        for name in ("Vivek", "Amit", "Neha"):
            self.change(name, "Raj", self.later)
        final = plan.get_workspace(self.later, validate=True)
        self.assertFalse(final["effective"] or final["findings"])
        self.assertEqual(len(final["blocking"]), 2)
        with self.assertRaises(UserError):
            plan.action_review(final["revision"])
        plan.change_ids.filtered(lambda c: c.effective_date == self.day).unlink()
        with self.assertRaises(UserError):
            plan.action_review(final["revision"])
        plan.action_review(plan.revision)
        self.assertEqual(plan.get_workspace()["state"], "reviewed")

    def test_workspace_access(self):
        for archived in (False, True):
            if archived:
                self.plan.action_archive_plan()
            for user, company in ((self.internal, self.a), (self.other, self.b), (self.other, self.a)):
                plan = self.plan.with_user(user).with_context(allowed_company_ids=[company.id])
                for call in (plan.action_open_chart, lambda: plan.get_workspace(validate=True),
                             plan.action_review, plan.action_validate):
                    with self.assertRaises(AccessError):
                        call()

    def test_transfer_and_restore(self):
        self.change("Amit", "Neha")
        self.change("Amit", "Raj", self.later)
        data = self.plan.get_workspace(self.day)
        self.assertEqual(data["changed_ids"], [self.ids["Amit"]])
        self.assertEqual(data["direct_reports_after"][self.ids["Amit"]], 3)
        self.assertEqual(data["effective"], {self.ids["Amit"]: self.day.isoformat()})
        restored = self.plan.get_workspace(self.later)
        self.assertFalse(restored["changed_ids"] or restored["effective"])
        self.assertEqual(len(self.plan.change_ids), 2)

    def test_import_guards(self):
        self.change("Amit", "Neha")
        self.plan.action_review()
        for fields, values in [
            ([".id", "name"], [str(self.plan.id), "Invalid edit"]),
            (["name", "state"], ["Invalid create", "reviewed"]),
        ]:
            result = self.Plan.load(fields, [values])
            self.assertFalse(result["ids"])
            self.assertTrue(any(m["type"] == "error" for m in result["messages"]))
        self.assertEqual(self.plan.name, "Engineering")
        self.assertEqual(self.plan.state, "reviewed")
