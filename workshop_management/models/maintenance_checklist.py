from odoo import models, fields


class MaintenanceChecklist(models.Model):
    _name = "maintenance.checklist"
    _description = "Maintenance Checklist"
    _order = "id"

    schedule_id = fields.Many2one(
        "maintenance.schedule",
        ondelete="cascade"
    )

    job_sheet_id = fields.Many2one(
        "workshop.job.sheet",
        ondelete="cascade"
    )

    name = fields.Char(
        "Checklist Item",
        required=True
    )

    parameter = fields.Char()

    expected_value = fields.Char()

    actual_value = fields.Char()

    remarks = fields.Text()

    status = fields.Selection([
        ("ok", "OK"),
        ("not_ok", "Not OK")
    ], string="Status")