from odoo import api, fields, models, _
from odoo.exceptions import AccessError


class OrgPlanSnapshot(models.Model):
    _name = "gt.org.plan.snapshot"
    _description = "Captured Reporting Line"
    _rec_name = "employee_name"
    _order = "employee_key"

    plan_id = fields.Many2one("gt.org.plan", required=True, ondelete="restrict", index=True)
    company_id = fields.Many2one(related="plan_id.company_id", store=True, index=True)
    employee_key = fields.Integer(required=True)
    employee_name = fields.Char(required=True)
    department_name = fields.Char()
    job_title = fields.Char()
    baseline_manager_key = fields.Integer()
    manager_name = fields.Char()
    manager_reference_status = fields.Selection([
        ("valid", "In scope"), ("none", "No manager"), ("unavailable", "Unavailable"),
    ], required=True)

    _unique_employee = models.Constraint(
        "UNIQUE(plan_id, employee_key)", "An employee can only be captured once per plan."
    )

    @api.model_create_multi
    def create(self, vals_list):
        raise AccessError(_("Only baseline capture can create reporting lines."))

    def write(self, vals):
        raise AccessError(_("Captured reporting lines cannot be changed."))

    def unlink(self):
        raise AccessError(_("Captured reporting lines cannot be deleted."))

    def _insert_capture(self, rows):
        # Source access was checked on the plan. Discard all client defaults.
        return super(OrgPlanSnapshot, self.with_context({}).sudo()).create(rows)
