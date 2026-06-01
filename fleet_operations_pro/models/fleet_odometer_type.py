# -*- coding: utf-8 -*-

from odoo import models, fields


class FleetOdometerType(models.Model):
    """
    Defines the types of odometers a vehicle can have.
    e.g. KM Meter, Hr Meter, FE Hr Meter, BE Hr Meter

    Configured once under Fleet → Configuration → Odometer Types.
    The user then selects which types apply to each vehicle
    via the odometer_type_ids Many2many on fleet.vehicle.
    """
    _name = 'fleet.odometer.type'
    _description = 'Fleet Odometer Type'
    _order = 'sequence, name'

    name = fields.Char(string='Meter Name', required=True)
    code = fields.Char(
        string='Code',
        required=True,
        help='Short code used internally. e.g. km, hr, fe_hr, be_hr'
    )
    uom = fields.Selection([
        ('km', 'Kilometers (km)'),
        ('hr', 'Hours (hr)'),
    ], string='Unit of Measure', required=True, default='km')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('code_unique', 'unique(code)', 'Odometer type code must be unique!'),
    ]
