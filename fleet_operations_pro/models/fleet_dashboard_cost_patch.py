# -*- coding: utf-8 -*-

from odoo import api, models
import logging

_logger = logging.getLogger(__name__)


class FleetDashboardCostPatch(models.Model):
    _inherit = 'fleet.dashboard'

    @api.model
    def get_vehicle_cost_table_data(self, limit=10):
        """Return aggregated vehicle cost data for the dashboard table."""
        try:
            limit = max(1, min(int(limit or 10), 100))
            rows = self.env['fleet.vehicle.cost.report'].get_vehicle_cost_summary(
                limit=limit
            )

            currency = self.env.company.currency_id
            currency_symbol = currency.symbol or ''
            currency_code = currency.name or ''

            for row in rows:
                for key in (
                    'wo_spare_parts_cost',
                    'maint_cost',
                    'log_cost',
                    'fuel_cost',
                    'total_cost',
                    'cost_per_km',
                ):
                    row[key] = round(row.get(key) or 0.0, 2)

                row['distance_km'] = round(
                    row.get('distance_km') or 0.0, 1
                )
                row['fuel_qty'] = round(
                    row.get('fuel_qty') or 0.0, 1
                )
                row['currency_symbol'] = currency_symbol
                row['currency_code'] = currency_code

            return rows
        except Exception as exc:
            _logger.error(
                'get_vehicle_cost_table_data failed: %s',
                exc,
                exc_info=True,
            )
            return []
