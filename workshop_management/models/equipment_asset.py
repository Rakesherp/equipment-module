from odoo import models, fields, api


class EquipmentAsset(models.Model):
    _name = "equipment.asset"
    _description = "Equipment Asset"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # ========================
    # BASIC INFO
    # ========================
    name = fields.Char(required=True, tracking=True)
    asset_code = fields.Char(string="Asset Code", tracking=True)

    asset_type = fields.Selection([
        ("vehicle", "Vehicle"),
        ("machine", "Machine"),
        ("equipment", "Equipment")
    ], tracking=True)

    # ========================
    # TECHNICAL DETAILS
    # ========================
    manufacturer = fields.Char()
    model = fields.Char()
    serial_number = fields.Char()

    purchase_date = fields.Date()

    # ========================
    # PROJECT & LOCATION
    # ========================
    project_id = fields.Many2one(
        "project.project",
        string="Current Project",
        tracking=True
    )

    current_location = fields.Char(
        string="Current Location"
    )

    # workshop_id = fields.Many2one(
    #     "workshop.branch",
    #     string="Workshop"
    # )

    # ========================
    # USAGE
    # ========================
    hour_meter = fields.Float(
        string="Running Hours"
    )

    odometer = fields.Float(
        string="Odometer"
    )

    # ========================
    # STATUS
    # ========================
    status = fields.Selection([
        ("active", "Active"),
        ("idle", "Idle"),
        ("breakdown", "Breakdown"),
        ("repair", "Under Repair"),
        ("scrap", "Scrap")
    ], default="active", tracking=True)

    # ========================
    # RELATIONS
    # ========================
    job_ids = fields.One2many(
        "workshop.job.sheet",
        "equipment_id",
        string="Job Sheets"
    )

    movement_ids = fields.One2many(
        "asset.movement",
        "equipment_id",
        string="Movement History"
    )

    fuel_log_ids = fields.One2many(
        "fuel.log",
        "equipment_id"
    )

    logsheet_ids = fields.One2many(
        "equipment.log.sheet",
        "equipment_id"
    )

    # ========================
    # COMPUTED
    # ========================
    job_count = fields.Integer(
        compute="_compute_job_count"
    )
    total_maintenance_cost = fields.Float(string="Total Maintenance Cost")
    total_fuel_cost = fields.Float(string="Total Fuel Cost")

    def _compute_job_count(self):
        for rec in self:
            rec.job_count = len(rec.job_ids)

    # ========================
    # ACTION BUTTON
    # ========================
    def action_view_jobs(self):
        return {
            "name": "Job Sheets",
            "type": "ir.actions.act_window",
            "res_model": "workshop.job.sheet",
            "view_mode": "list,form",
            "domain": [("equipment_id", "=", self.id)],
        }