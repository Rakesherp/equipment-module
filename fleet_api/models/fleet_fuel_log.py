# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class FleetFuelLog(models.Model):
    _inherit = 'fleet.fuel.log'

    distance_travelled = fields.Float(string="Distance Travelled (KM)")
    
    engine_run_time = fields.Float(
        string="Engine Run Hours"
    )  # 2:05:46 = 2.10 hrs

    initial_fuel = fields.Float(string="Initial Fuel (L)")
    filled = fields.Float(string="Filled Fuel (L)")
    fuel_consumed = fields.Float(string="Fuel Consumed (L)")
    final_fuel_level = fields.Float(string="Final Fuel (L)")

    mileage = fields.Float(string="Mileage KM/L")

    total_fillings = fields.Integer()
    total_thefts = fields.Integer()
    stolen_fuel = fields.Float(string="Stolen Fuel (L)")