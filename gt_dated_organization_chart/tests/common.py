from datetime import timedelta

from odoo import Command
from odoo.tests.common import TransactionCase, new_test_user


class PlanningCase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.a, cls.b = cls.env["res.company"].create([{"name": "Planning A"}, {"name": "Planning B"}])

        def user(login, group="hr.group_hr_manager", company=cls.a, both=False):
            return new_test_user(cls.env, login=login, context={'no_reset_password': True}, groups=group, company_id=company.id,
                                 company_ids=[Command.set([cls.a.id, cls.b.id] if both else [company.id])])

        cls.admin = user("plan_a")
        cls.other = user("plan_b", company=cls.b)
        cls.multi = user("plan_ab", both=True)
        cls.officer = user("plan_officer", "hr.group_hr_user")
        cls.internal = user("plan_internal", "base.group_user")
        cls.portal = user("plan_portal", "base.group_portal")
        cls.people = {}
        Employee = cls.env["hr.employee"].with_company(cls.a).with_context(tracking_disable=True)
        for name, job, parent in [
            ("Raj", "CTO", None), ("Amit", "Development Manager", "Raj"),
            ("Neha", "Engineering Manager", "Raj"), ("Ravi", "Developer", "Amit"),
            ("Priya", "Developer", "Amit"), ("Karan", "Developer", "Amit"),
            ("Mehul", "Developer", "Neha"), ("Vivek", "Team Lead", "Raj"),
        ]:
            cls.people[name] = Employee.create({"name": name, "job_title": job,
                                                "parent_id": cls.people[parent].id if parent else False})
        cls.outside = Employee.with_company(cls.b).create({"name": "Outside", "company_id": cls.b.id})
        cls.inactive = Employee.create({"name": "Inactive"})
        cls.inactive.action_archive()
        cls.Plan = cls.env["gt.org.plan"].with_user(cls.admin).with_context(allowed_company_ids=[cls.a.id])
        cls.Change = cls.Plan.env["gt.org.plan.change"]
        cls.plan = cls.capture()
        cls.ids = {s.employee_name: s.id for s in cls.plan.snapshot_ids}
        cls.day = cls.plan.baseline_date + timedelta(days=3)
        cls.later = cls.day + timedelta(days=4)

    @classmethod
    def capture(cls):
        plan = cls.Plan.create({"name": "Engineering"})
        plan.action_capture_baseline()
        plan.allowed_root_ids = plan.snapshot_ids.filtered(lambda s: s.employee_name == "Raj")
        return plan

    def change(self, name, manager, day=None):
        return self.Change.create({"plan_id": self.plan.id, "employee_snapshot_id": self.ids[name],
                                   "effective_date": day or self.day,
                                   "new_manager_snapshot_id": self.ids.get(manager, False)})

    def managers(self):
        return {name: emp.parent_id.id for name, emp in self.people.items()}
