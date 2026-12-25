from odoo import Command
from odoo.exceptions import AccessError, UserError, ValidationError

from .common import PlanningCase


class TestSecurity(PlanningCase):
    def test_guards(self):
        """T42-43, T51"""
        for vals in ({"state": "reviewed"}, {"baseline_date": self.day}, {"reviewed_by": self.admin.id},
                     {"snapshot_ids": [Command.create({})]}, {"allowed_root_ids": [Command.create({})]}):
            with self.assertRaises(AccessError):
                self.plan.write(vals)
            with self.assertRaises(AccessError):
                self.Plan.create(dict(vals, name="Injected"))
        plan = self.Plan.with_context(default_state="reviewed", default_reviewed_by=self.admin.id,
                                      default_snapshot_ids=[Command.create({})]).create({"name": "Defaults"})
        self.assertEqual(plan.state, "draft")
        self.assertFalse(plan.reviewed_by or plan.snapshot_ids)

    def test_child_defaults(self):
        """T28-29, T51 — context defaults cannot move or populate a change."""
        change = self.Change.with_context(default_company_id=self.b.id,
            default_new_manager_snapshot_id=self.ids["Amit"]).create({
                "plan_id": self.plan.id, "employee_snapshot_id": self.ids["Priya"],
                "effective_date": self.day})
        self.assertEqual(change.company_id, self.a)
        self.assertFalse(change.new_manager_snapshot_id)
        with self.assertRaises(AccessError):
            change.write({"company_id": self.b.id})
        with self.assertRaises(ValidationError):
            change.write({"effective_date": self.plan.baseline_date})

    def test_denied(self):
        """T46-48, T52"""
        change = self.change("Ravi", "Raj")
        for user in (self.internal, self.officer, self.portal, self.env.ref("base.public_user")):
            for record in (self.plan, self.plan.snapshot_ids[:1], change):
                target = record.with_user(user).with_context({})
                for operation in (lambda: target.read(["display_name"]), lambda: target.search_read([]),
                                  lambda: target._read_group([], [], ["__count"])):
                    with self.assertRaises(AccessError):
                        operation()
                with self.assertRaises(UserError):
                    target.export_data(["display_name"])
            plan = self.plan.with_user(user).with_context({})
            for action in (plan.action_validate, plan.action_capture_baseline, plan.action_review,
                           plan.action_archive_plan, plan.get_drift, lambda: plan.get_projection(self.day)):
                with self.assertRaises(AccessError):
                    action()

    def test_scope(self):
        """T28-29, T49-52"""
        second = self.capture()
        other = self.Plan.with_user(self.other).with_context(allowed_company_ids=[self.b.id]).create(
            {"name": "Other"})
        other.action_capture_baseline()
        foreign = other.snapshot_ids[:1]
        other_change = other.env["gt.org.plan.change"].create({
            "plan_id": other.id, "employee_snapshot_id": foreign.id, "effective_date": self.day})
        for record in (other, foreign, other_change):
            target = record.with_env(self.Plan.env)
            self.assertFalse(target.search([("id", "=", target.id)]))
            with self.assertRaises(AccessError):
                target.read(["display_name"])
        for companies in ([self.a.id], [self.b.id]):
            with self.assertRaises(AccessError):
                other.with_user(self.admin).with_context(allowed_company_ids=companies).get_projection(self.day)
        multi = self.plan.with_user(self.multi).with_context(allowed_company_ids=[self.a.id, self.b.id])
        self.assertEqual(len(multi.search([("id", "in", [multi.id, other.id])])), 2)
        for line in (foreign, second.snapshot_ids[:1]):
            for cmd in (Command.set([line.id]), Command.link(line.id)):
                with self.assertRaises(ValidationError):
                    multi.write({"allowed_root_ids": [cmd]})
            for emp, manager in [(self.ids["Ravi"], line.id), (line.id, False)]:
                with self.assertRaises(ValidationError):
                    multi.env["gt.org.plan.change"].create({"plan_id": multi.id, "employee_snapshot_id": emp,
                        "new_manager_snapshot_id": manager, "effective_date": self.day})
        with self.assertRaises(AccessError):
            multi.write({"change_ids": [Command.delete(other_change.id)]})
        with self.assertRaises(AccessError):
            other_change.write({"plan_id": multi.id})
