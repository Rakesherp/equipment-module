from odoo import models, fields, api
from odoo.exceptions import ValidationError


class EquipmentLogSheet(models.Model):
    _name = "equipment.log.sheet"
    _description = "Equipment Daily Log Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    name = fields.Char(default="New")

    date = fields.Date(
        default=fields.Date.today,
        tracking=True
    )

    equipment_id = fields.Many2one(
        "equipment.asset",
        required=True,
        tracking=True
    )

    project_id = fields.Many2one(
        "project.project",
        related="equipment_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch"
    )

    operator_id = fields.Many2one(
        "hr.employee",
        string="Operator"
    )

    # =========================
    # HOURS
    # =========================
    start_hour = fields.Float()
    end_hour = fields.Float()

    running_hours = fields.Float(
        compute="_compute_hours",
        store=True
    )

    downtime_hours = fields.Float()

    # =========================
    # FUEL
    # =========================
    fuel_issued = fields.Float(
        string="Fuel Issued (Litres)"
    )

    fuel_efficiency = fields.Float(
        compute="_compute_efficiency",
        store=True
    )

    # =========================
    # PRODUCTIVITY
    # =========================
    productivity = fields.Float(
        string="Output / Productivity"
    )

    remarks = fields.Text()

    # =========================
    # STATUS
    # =========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("confirmed", "Confirmed"),
        ("done", "Done")
    ], default="draft", tracking=True)

    # =========================
    # COMPUTE HOURS
    # =========================
    @api.depends("start_hour", "end_hour")
    def _compute_hours(self):
        for rec in self:
            if rec.end_hour >= rec.start_hour:
                rec.running_hours = rec.end_hour - rec.start_hour
            else:
                rec.running_hours = 0

    # =========================
    # FUEL EFFICIENCY
    # =========================
    @api.depends("running_hours", "fuel_issued")
    def _compute_efficiency(self):
        for rec in self:
            if rec.fuel_issued:
                rec.fuel_efficiency = rec.running_hours / rec.fuel_issued
            else:
                rec.fuel_efficiency = 0

    # =========================
    # WORKFLOW
    # =========================
    def action_confirm(self):
        for rec in self:
            rec.state = "confirmed"

    def action_done(self):
        for rec in self:
            rec.state = "done"

    def action_reset(self):
        for rec in self:
            rec.state = "draft"

    # =========================
    # VALIDATION
    # =========================
    @api.constrains("end_hour", "start_hour")
    def _check_hours(self):
        for rec in self:
            if rec.end_hour and rec.start_hour:
                if rec.end_hour < rec.start_hour:
                    raise ValidationError("End hour cannot be less than start hour.")