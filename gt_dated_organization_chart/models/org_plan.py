from odoo import Command, api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

from .org_projection import boundaries, issues, project


class OrgPlan(models.Model):
    _name = "gt.org.plan"
    _description = "Dated Organization Plan"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(required=True)
    company_id = fields.Many2one("res.company", required=True, index=True, default=lambda self: self.env.company)
    state = fields.Selection([("draft", "Draft"), ("reviewed", "Reviewed"), ("archived", "Archived")],
                             required=True, default="draft", readonly=True, tracking=True)
    baseline_date = fields.Date(readonly=True, tracking=True)
    baseline_captured_at = fields.Datetime(readonly=True)
    baseline_timezone = fields.Char(readonly=True)
    baseline_captured_by = fields.Many2one("res.users", readonly=True, ondelete="restrict")
    reviewed_by = fields.Many2one("res.users", readonly=True, ondelete="restrict")
    reviewed_at = fields.Datetime(readonly=True)
    archived_by = fields.Many2one("res.users", readonly=True, ondelete="restrict")
    archived_at = fields.Datetime(readonly=True)
    snapshot_ids = fields.One2many("gt.org.plan.snapshot", "plan_id", readonly=True)
    change_ids = fields.One2many("gt.org.plan.change", "plan_id")
    allowed_root_ids = fields.Many2many("gt.org.plan.snapshot", string="Allowed Roots")
    notes = fields.Text()
    revision = fields.Integer(readonly=True)

    def _authorize(self, operation="read"):
        if not self.env.user.has_group("hr.group_hr_manager"):
            raise AccessError(_("Only HR administrators can access organization plans."))
        self.check_access(operation)
        if self.company_id - self.env.companies:
            raise AccessError(_("Select an authorized company."))

    def _lock_draft(self, touch=False):
        self._authorize("write")
        self.lock_for_update()
        for plan in self:
            if plan.state != "draft":
                raise UserError(_("Only draft plans can be edited."))
            if touch:
                # Child edits must version the parent under repeatable read.
                super(OrgPlan, plan).write({"revision": plan.revision + 1})
                plan.flush_recordset(["revision"])

    def _check_members(self, ids):
        self.ensure_one()
        members = set(self.snapshot_ids.ids)
        if any(type(i) is not int or i not in members for i in ids):
            raise ValidationError(_("Choose employees captured in this plan."))

    @api.model_create_multi
    def create(self, vals_list):
        self._authorize("create")
        rows = []
        for vals in vals_list:
            if set(vals) - {"name", "company_id", "notes"}:
                raise AccessError(_("Create an empty draft before capturing a baseline."))
            company = vals.get("company_id", self.env.company.id)
            if company not in self.env.companies.ids:
                raise AccessError(_("Select an authorized company."))
            rows.append(dict(vals, company_id=company, state="draft", revision=0,
                             baseline_date=False, baseline_captured_at=False, baseline_timezone=False,
                             baseline_captured_by=False, reviewed_by=False, reviewed_at=False,
                             archived_by=False, archived_at=False, snapshot_ids=[], change_ids=[],
                             allowed_root_ids=[]))
        clean = self.with_context({k: v for k, v in self.env.context.items()
                                   if not k.startswith("default_")})
        return super(OrgPlan, clean).create(rows).with_env(self.env)

    def write(self, vals):
        self._lock_draft(touch=bool({"change_ids", "allowed_root_ids"} & vals.keys()))
        if set(vals) - {"name", "company_id", "notes", "allowed_root_ids", "change_ids"}:
            raise AccessError(_("Use the workflow buttons to manage the plan."))
        if "company_id" in vals:
            if vals["company_id"] not in self.env.companies.ids:
                raise AccessError(_("Select an authorized company."))
            if any(p.baseline_date and p.company_id.id != vals["company_id"] for p in self):
                raise ValidationError(_("The captured company cannot change."))
        for plan in self:
            for cmd in vals.get("allowed_root_ids", []):
                if cmd[0] == Command.SET:
                    plan._check_members(cmd[2])
                elif cmd[0] in (Command.LINK, Command.UNLINK):
                    plan._check_members([cmd[1]])
                elif cmd[0] != Command.CLEAR:
                    raise AccessError(_("Select existing captured roots."))
            for cmd in vals.get("change_ids", []):
                if cmd[0] in (Command.UPDATE, Command.DELETE) and cmd[1] in plan.change_ids.ids:
                    continue
                if cmd[0] != Command.CREATE or "plan_id" in cmd[2]:
                    raise AccessError(_("Edit changes only within their own plan."))
        return super().write(vals)

    def unlink(self):
        raise AccessError(_("Archive plans to preserve their history."))

    def _live(self, labels=False):
        # Do not inherit client version selectors, inactive flags or company scope.
        company = self.company_id.id
        employees = self.env["hr.employee"].with_context(
            {}, allowed_company_ids=[company], lang=self.env.user.lang, tz=self.env.user.tz or "UTC",
        ).search_fetch([("company_id", "=", company), ("active", "=", True)],
                       ["parent_id"] + (["name", "department_id", "job_title"] if labels else []),
                       order="id")
        names = {e.id: e.name if labels else None for e in employees}
        departments = {}
        if labels:
            departments = {d.id: d.name for d in employees.env["hr.department"].search_fetch(
                [("id", "in", employees.department_id.ids)], ["name"])}
        rows = {}
        for emp in employees:
            parent = emp.parent_id.id
            status = "valid" if parent in names else "unavailable" if parent else "none"
            row = {"baseline_manager_key": parent if status == "valid" else 0,
                   "manager_reference_status": status}
            if labels:
                row.update(plan_id=self.id, employee_key=emp.id, employee_name=names[emp.id],
                           department_name=departments.get(emp.department_id.id),
                           job_title=emp.job_title, manager_name=names.get(parent))
            rows[emp.id] = row
        return rows

    def action_capture_baseline(self):
        self.ensure_one()
        self._lock_draft()
        if self.baseline_date:
            raise UserError(_("This plan already has a baseline."))
        now = fields.Datetime.now()
        tz = self.env.user.tz or "UTC"
        day = fields.Datetime.context_timestamp(self.with_context(tz=tz), now).date()
        rows = self._live(labels=True)
        if not rows:
            raise UserError(_("No active employees are available for capture."))
        with self.env.cr.savepoint():
            self.env["gt.org.plan.snapshot"]._insert_capture(list(rows.values()))
            super().write({"baseline_date": day, "baseline_captured_at": now,
                           "baseline_timezone": tz, "baseline_captured_by": self.env.uid})
        return True

    def _require_capture(self):
        self.ensure_one()
        self._authorize()
        if not self.baseline_date:
            raise UserError(_("Capture a baseline first."))

    def get_drift(self):
        self._require_capture()
        live = self._live()
        frozen = {s.employee_key: s for s in self.snapshot_ids}
        added = len(live.keys() - frozen.keys())
        removed = len(frozen.keys() - live.keys())
        changed = sum(live[k]["baseline_manager_key"] != frozen[k].baseline_manager_key
                      or live[k]["manager_reference_status"] != frozen[k].manager_reference_status
                      for k in live.keys() & frozen.keys())
        return {"stale": bool(added or removed or changed), "added": added,
                "removed": removed, "manager_changes": changed,
                "unavailable": sum(r["manager_reference_status"] == "unavailable" for r in live.values())}

    def _graph(self):
        snaps = self.snapshot_ids
        index = {s.employee_key: s.id for s in snaps}
        baseline = {s.id: index.get(s.baseline_manager_key) for s in snaps}
        unavailable = {s.id for s in snaps if s.manager_reference_status == "unavailable"}
        allowed = set(self.allowed_root_ids.ids)
        changes = [(c.effective_date, c.employee_snapshot_id.id, c.new_manager_snapshot_id.id or None)
                   for c in self.change_ids]
        if not allowed.issubset(baseline) or any(
            e not in baseline or (m is not None and m not in baseline) or d <= self.baseline_date
            for d, e, m in changes
        ):
            raise ValidationError(_("Invalid plan references or dates."))
        return baseline, unavailable, allowed, changes

    def _finding(self, day, code, members, names):
        messages = {
            "MISSING_MANAGER": _("Assign a manager or designate an allowed root."),
            "MANAGER_UNAVAILABLE": _("The captured manager is outside the available baseline."),
            "SELF_REPORTING": _("An employee cannot report to themselves."),
            "CIRCULAR_REPORTING": _("These reporting lines form a cycle."),
        }
        return {"code": code, "severity": "error", "employee_ids": members,
                "labels": [names[i] for i in members], "date": day.isoformat(), "message": messages[code]}

    def get_projection(self, preview_date):
        self._require_capture()
        try:
            day = fields.Date.to_date(preview_date)
        except (TypeError, ValueError, AttributeError):
            day = None
        if (not day or day < self.baseline_date
                or isinstance(preview_date, str) and preview_date != day.isoformat()):
            raise ValidationError(_("Choose the baseline date or a later date."))
        result = project(self.baseline_date, day, *self._graph())
        result["nodes"] = [{"id": s.id, "name": s.employee_name, "department": s.department_name,
                            "job_title": s.job_title} for s in self.snapshot_ids]
        names = {s.id: s.employee_name for s in self.snapshot_ids}
        result["findings"] = [self._finding(day, code, members, names)
                              for code, members in result["findings"]]
        result["baseline_findings"] = [
            self._finding(self.baseline_date, code, members, names)
            for code, members in result["baseline_findings"]
        ]
        result["drift"] = self.get_drift()
        return result

    def action_open_chart(self):
        self.ensure_one()
        self._authorize()
        return {"type": "ir.actions.client", "tag": "gt_dated_organization_chart.workspace",
                "name": _("Organization Planning"), "params": {"plan_id": self.id}}

    def get_workspace(self, preview_date=None, validate=False):
        """Single authorized snapshot. Maps use snapshot IDs and dates are ISO calendar days.

        Without capture only plan metadata is returned. With validate, check the
        same ordered date batches as review and return the first failing batch.
        """
        self.ensure_one()
        self._authorize()
        dates = sorted(set(self.change_ids.mapped("effective_date")))
        data = {"id": self.id, "name": self.name, "company": self.company_id.name,
                "state": self.state, "revision": self.revision, "baseline_date": self.baseline_date,
                "captured_at": self.baseline_captured_at, "timezone": self.baseline_timezone,
                "dates": [d.isoformat() for d in dates]}
        if not self.baseline_date:
            return data
        if preview_date is None:
            preview_date = dates[0] if dates else self.baseline_date
        data.update(self.get_projection(preview_date))
        data["summary"]["affected"] = len({i for f in data["findings"] for i in f["employee_ids"]})
        changed = set(data["changed_ids"])
        data["effective"] = {
            c.employee_snapshot_id.id: c.effective_date.isoformat()
            for c in self.change_ids.sorted("effective_date")
            if c.employee_snapshot_id.id in changed and c.effective_date.isoformat() <= data["preview_date"]
        }
        if validate:
            data["blocking"] = self._first_invalid_batch()
        return data

    def _first_invalid_batch(self):
        baseline, unavailable, allowed, changes = self._graph()
        names = {s.id: s.employee_name for s in self.snapshot_ids}
        for day, managers, unresolved in boundaries(baseline, unavailable, changes):
            errors = [self._finding(day, code, members, names)
                      for code, members in issues(managers, unresolved, allowed)]
            if errors:
                return errors
        return []

    def _validate_boundaries(self):
        self._require_capture()
        if not self.change_ids:
            raise UserError(_("Add at least one planned change."))
        if self.get_drift()["stale"]:
            raise UserError(_("The live structure has changed. Capture a new plan before review."))
        errors = self._first_invalid_batch()
        if errors:
            raise ValidationError("\n".join(
                f"{f['date']} — {', '.join(f['labels'])} — {f['message']}" for f in errors
            ))

    def action_validate(self):
        self._validate_boundaries()
        return {"type": "ir.actions.client", "tag": "display_notification",
                "params": {"type": "success", "message": _("All planned dates are valid.")}}

    def action_review(self, revision=None):
        self.ensure_one()
        self._lock_draft()
        if revision is not None and revision != self.revision:
            raise UserError(_("The plan changed. Reload before reviewing."))
        self._validate_boundaries()
        return super().write({"state": "reviewed", "reviewed_by": self.env.uid,
                              "reviewed_at": fields.Datetime.now()})

    def action_archive_plan(self):
        self.ensure_one()
        self._authorize("write")
        self.lock_for_update()
        if self.state == "archived":
            raise UserError(_("This plan is already archived."))
        return super().write({"state": "archived", "archived_by": self.env.uid,
                              "archived_at": fields.Datetime.now()})
