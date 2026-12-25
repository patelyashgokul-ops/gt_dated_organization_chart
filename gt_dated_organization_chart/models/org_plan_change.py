from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


class OrgPlanChange(models.Model):
    _name = "gt.org.plan.change"
    _description = "Planned Reporting Change"
    _rec_name = "employee_snapshot_id"
    _order = "effective_date, employee_snapshot_id"

    plan_id = fields.Many2one("gt.org.plan", required=True, index=True, ondelete="restrict")
    company_id = fields.Many2one(related="plan_id.company_id", store=True, index=True)
    employee_snapshot_id = fields.Many2one("gt.org.plan.snapshot", "Employee", required=True,
                                           ondelete="restrict")
    new_manager_snapshot_id = fields.Many2one("gt.org.plan.snapshot", "New Manager",
                                              ondelete="restrict", help="Leave empty to remove the manager.")
    effective_date = fields.Date(required=True)
    reason = fields.Char()

    _unique_date = models.Constraint(
        "UNIQUE(plan_id, employee_snapshot_id, effective_date)",
        "Only one change per employee and effective date is permitted.",
    )

    def _check_values(self, plan, vals, members, current=None):
        day = fields.Date.to_date(vals.get("effective_date", current and current.effective_date))
        if not plan.baseline_date or not day or day <= plan.baseline_date:
            raise ValidationError(_("Choose an effective date after baseline capture."))
        employee = vals.get("employee_snapshot_id", current and current.employee_snapshot_id.id)
        manager = vals.get("new_manager_snapshot_id", current and current.new_manager_snapshot_id.id)
        if (type(employee) is not int or employee not in members
                or manager and (type(manager) is not int or manager not in members)):
            raise ValidationError(_("Choose employees captured in this plan."))
        return (plan.id, employee, day)

    @api.model_create_multi
    def create(self, vals_list):
        self.check_access("create")
        rows, keys = [], set()
        for vals in vals_list:
            if set(vals) - {"plan_id", "employee_snapshot_id", "new_manager_snapshot_id",
                            "effective_date", "reason"}:
                raise AccessError(_("Unexpected change fields."))
            rows.append({"new_manager_snapshot_id": False, **vals})
        plans = self.env["gt.org.plan"].browse(sorted({v["plan_id"] for v in rows if v.get("plan_id")}))
        plans._lock_draft(touch=True)
        members = {p.id: set(p.snapshot_ids.ids) for p in plans}
        for vals in rows:
            if not vals.get("plan_id"):
                raise ValidationError(_("Select a plan."))
            key = self._check_values(plans.browse(vals["plan_id"]), vals, members[vals["plan_id"]])
            if key in keys:
                raise ValidationError(_("Duplicate employee and date."))
            keys.add(key)
        if keys.intersection((c.plan_id.id, c.employee_snapshot_id.id, c.effective_date)
                             for c in plans.change_ids):
            raise ValidationError(_("A change already exists for this employee and date."))
        # Never let default_company_id override the stored parent relation.
        clean = self.with_context({k: v for k, v in self.env.context.items()
                                   if not k.startswith("default_")})
        return super(OrgPlanChange, clean).create(rows).with_env(self.env)

    def write(self, vals):
        self.check_access("write")
        if set(vals) - {"employee_snapshot_id", "new_manager_snapshot_id", "effective_date", "reason"}:
            raise AccessError(_("Changes cannot be moved between plans."))
        plans = self.plan_id
        plans._lock_draft(touch=True)
        keys = {(c.plan_id.id, c.employee_snapshot_id.id, c.effective_date)
                for c in plans.change_ids - self}
        members = {p.id: set(p.snapshot_ids.ids) for p in plans}
        for change in self:
            key = self._check_values(change.plan_id, vals, members[change.plan_id.id], change)
            if key in keys:
                raise ValidationError(_("Duplicate employee and date."))
            keys.add(key)
        return super().write(vals)

    def unlink(self):
        self.check_access("unlink")
        self.plan_id._lock_draft(touch=True)
        return super().unlink()
