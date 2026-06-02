# -*- coding: utf-8 -*-
"""
fleet_dashboard_cost_patch.py
==============================
Extends fleet.dashboard to expose vehicle cost table data
for the OWL dashboard component.

Add this file to fleet_operations_pro/models/ and register it in __init__.py
"""

from odoo import models, api
import logging

_logger = logging.getLogger(__name__)


class FleetDashboardCostPatch(models.Model):
    _inherit = 'fleet.dashboard'

    @api.model
    def get_vehicle_cost_table_data(self, limit=10):
        """
        Returns top-N vehicles by total cost for the dashboard cost table.

        Called from OWL component:
            await this.orm.call('fleet.dashboard', 'get_vehicle_cost_table_data', []);

        Returns list of dicts:
            vehicle_name, license_plate, category,
            wo_spare_parts_cost, maint_cost, log_cost, fuel_cost,
            total_cost, distance_km, fuel_qty, cost_per_km
        """
        try:
            rows = self.env['fleet.vehicle.cost.report'].get_vehicle_cost_summary(
                limit=limit
            )
            # Format monetary values with 2 dp for JS consumption
            for row in rows:
                for key in (
                    'wo_spare_parts_cost', 'maint_cost', 'log_cost',
                    'fuel_cost', 'total_cost', 'cost_per_km',
                ):
                    row[key] = round(row.get(key) or 0.0, 2)
                row['distance_km'] = round(row.get('distance_km') or 0.0, 1)
                row['fuel_qty']    = round(row.get('fuel_qty') or 0.0, 1)
            return rows
        except Exception as exc:
            _logger.error('get_vehicle_cost_table_data failed: %s', exc, exc_info=True)
            return []
