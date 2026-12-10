from odoo import fields, models


class FleetVehicle(models.Model):
    _inherit = 'fleet.vehicle'

    workshop_id = fields.Many2one(
        'workshop.branch',
        string='Home Workshop',
        tracking=True,
        help='Garage that receives this vehicle when a maintenance schedule opens a job.',
    )
