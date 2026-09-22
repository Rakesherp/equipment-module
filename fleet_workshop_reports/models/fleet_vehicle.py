from odoo import fields, models


class FleetVehicle(models.Model):
    _inherit = "fleet.vehicle"

    fuel_limit_ltr_hr = fields.Float(
        string="Fuel Limit (Ltr/Hr)",
        digits=(16, 2),
        help=(
            "Expected maximum fuel consumption for this vehicle "
            "in litres per running hour. Used by the Fuel Consumption Report."
        ),
    )