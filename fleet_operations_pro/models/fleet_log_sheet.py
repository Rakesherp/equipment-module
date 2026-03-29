from odoo import models, fields, api
from odoo.exceptions import ValidationError


class FleetLogSheet(models.Model):
    _name = "fleet.log.sheet"
    _description = "fleet Daily Log Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    #name = fields.Char(default="New")
    name = fields.Char(
        string='Reference',
        compute='_compute_log_name',
        store=True
    )

    date = fields.Date(
        default=fields.Date.today,
        tracking=True
    )
    date = fields.Date(
        string='Date',
        required=True,
        default=fields.Date.today,
        tracking=True,
        help='Date of Log'
    )

    # equipment_id = fields.Many2one(
    #     "equipment.asset",
    #     required=True,
    #     tracking=True
    # )
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        ondelete='cascade',
        tracking=True,
        help='Vehicle for which fuel was filled'
    )
    driver_id = fields.Many2one(
        'fleet.driver',
        string='Driver',
        tracking=True,
        help='Driver who filled the fuel'
    )

    project_id = fields.Many2one(
        "project.project",
        related="vehicle_id.project_id",
        store=True
    )

    # workshop_id = fields.Many2one(
    #     "workshop.branch"
    # )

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

    @api.depends('vehicle_id', 'date')
    def _compute_log_name(self):
        for log in self:
            if log.vehicle_id and log.date:
                log.name = f"{log.vehicle_id.license_plate} - {log.date}"
            else:
                log.name = 'New log sheet'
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