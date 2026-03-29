from odoo import models, fields, api
from odoo.exceptions import ValidationError


class WorkshopJobSheet(models.Model):
    _name = "workshop.job.sheet"
    _description = "Workshop Job Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # ========================
    # BASIC
    # ========================
    name = fields.Char(default="New", tracking=True)
    date = fields.Date(default=fields.Date.today)

    #equipment_id = fields.Many2one("equipment.asset", required=True, tracking=True)
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        ondelete='cascade',
        tracking=True,
        help='Vehicle for which fuel was filled'
    )

    technician_id = fields.Many2one("hr.employee")

    # ========================
    # AUTO FROM EQUIPMENT
    # ========================
    project_id = fields.Many2one(
        "project.project",
        related="vehicle_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch",
        store=True, required=True
    )

    asset_type = fields.Selection(
        related="vehicle_id.asset_type",
        store=True
    )

    # current_location = fields.Char(
    #     related="vehicle_id.current_location",
    #     store=True
    # )

    # ========================
    # ODOMETER
    # ========================
    last_odometer = fields.Float(
        related="vehicle_id.odometer",
        store=True
    )

    current_odometer = fields.Float()

    # ========================
    # COMPLAINT
    # ========================
    complaint = fields.Text(required=True)

    # ========================
    # CHECKLIST
    # ========================
    checklist_ids = fields.One2many("job.checklist", "job_id")

    # ========================
    # RELATIONS
    # ========================
    diagnosis_ids = fields.One2many("workshop.diagnosis", "job_sheet_id")
    work_order_ids = fields.One2many("workshop.work.order", "job_sheet_id")

    diagnosis_count = fields.Integer(compute="_compute_counts")
    workorder_count = fields.Integer(compute="_compute_counts")

    # ========================
    # STATUS
    # ========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("diagnosis", "Diagnosis"),
        ("approved", "Approved"),
        ("done", "Done"),
    ], default="draft", tracking=True)
    attachment_ids = fields.Many2many(
        "ir.attachment",
        string="Images",
        help="Upload equipment images / damage photos"
    )
    issue_description = fields.Text(
        store=True
    )
    schedule_id = fields.Many2one("maintenance.schedule")

    # ========================
    # COMPUTE
    # ========================
    def _compute_counts(self):
        for rec in self:
            rec.diagnosis_count = len(rec.diagnosis_ids)
            rec.workorder_count = len(rec.work_order_ids)

    # ========================
    # SEQUENCE
    # ========================
    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("workshop.job.sheet") or "JOB"
        return super().create(valslist)

    # ========================
    # ACTIONS
    # ========================
    def action_create_diagnosis(self):
        self.ensure_one()

        if not self.checklist_ids:
            raise ValidationError("Please complete checklist before diagnosis.")

        diagnosis = self.env["workshop.diagnosis"].create({
            "job_sheet_id": self.id,
            "technician_id": self.technician_id.id,
        })

        self.state = "diagnosis"

        return {
            "type": "ir.actions.act_window",
            "res_model": "workshop.diagnosis",
            "view_mode": "form",
            "res_id": diagnosis.id,
        }

    def action_view_diagnosis(self):
        return {
            "name": "Diagnosis",
            "type": "ir.actions.act_window",
            "res_model": "workshop.diagnosis",
            "view_mode": "list,form",
            "domain": [("job_sheet_id", "=", self.id)],
        }

    def action_view_workorder(self):
        return {
            "name": "Work Orders",
            "type": "ir.actions.act_window",
            "res_model": "workshop.work.order",
            "view_mode": "list,form",
            "domain": [("job_sheet_id", "=", self.id)],
        }

    def action_done(self):
        for rec in self:
            # update equipment odometer
            if rec.current_odometer:
                rec.equipment_id.odometer = rec.current_odometer
            rec.state = "done"


# ========================
# CHECKLIST
# ========================
class JobChecklist(models.Model):
    _name = "job.checklist"
    _description = "Job Checklist"

    job_id = fields.Many2one("workshop.job.sheet", ondelete="cascade")
    name = fields.Char(required=True)
    status = fields.Selection([
        ("ok", "OK"),
        ("not_ok", "Not OK"),
    ])