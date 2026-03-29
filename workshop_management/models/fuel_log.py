from odoo import models, fields, api


class FuelLog(models.Model):
    _name = "fuel.log"
    _description = "Fuel Log"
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

    # ✅ THIS FIXES YOUR ERROR
    operator_id = fields.Many2one(
        "hr.employee",
        string="Operator"
    )

    project_id = fields.Many2one(
        "project.project",
        related="equipment_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch"
    )

    # =========================
    # FUEL DETAILS
    # =========================
    fuel_qty = fields.Float(
        string="Fuel Quantity (Litres)",
        required=True
    )

    fuel_cost = fields.Float(
        string="Fuel Cost"
    )

    price_per_litre = fields.Float(
        compute="_compute_price",
        store=True
    )

    odometer = fields.Float(
        string="Odometer"
    )

    hour_meter = fields.Float(
        string="Hour Meter"
    )

    # =========================
    # COMPUTE
    # =========================
    @api.depends("fuel_qty", "fuel_cost")
    def _compute_price(self):
        for rec in self:
            if rec.fuel_qty:
                rec.price_per_litre = rec.fuel_cost / rec.fuel_qty
            else:
                rec.price_per_litre = 0.0