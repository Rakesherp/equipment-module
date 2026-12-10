# -*- coding: utf-8 -*-
from odoo import models


class FleetVehicleCostReport(models.Model):
    _inherit = 'fleet.vehicle.cost.report'

    def init(self):
        # Re-run when Workshop is installed or upgraded, after its tables exist.
        super().init()
