# -*- coding: utf-8 -*-
"""
fleet_log_sheet_api_fields.py  —  fleet_operations_pro module

Adds 6 new API traceability fields to fleet.log.sheet.
Place in fleet_operations_pro/models/ and import in __init__.py.

These fields are populated by fleet_api_service._create_log_sheet()
and allow operators to see exactly what the API returned vs what
they computed, making data issues easy to diagnose.

BACKGROUND — why these fields are needed:
  The Castlematic API returns CUMULATIVE totals (lifetime odometer,
  lifetime engine hours), not daily deltas. Raw API values must be
  stored so the system can compute deltas day-over-day correctly and
  so support staff can audit discrepancies.
"""

from odoo import models, fields


class FleetLogSheetAPIFields(models.Model):
    _inherit = 'fleet.log.sheet'

    # ── API Fuel Info section (visible in form — matches screenshot) ──────────

    api_mileage_raw = fields.Char(
        string='API Mileage (raw)',
        readonly=True,
        help='Raw cumulative mileage text returned by Castlematic API.\n'
             'Example: "67854 km"\n'
             'This is the TOTAL odometer reading, not the daily distance.',
    )
    api_engine_hours_raw = fields.Char(
        string='API Engine Hours (raw)',
        readonly=True,
        help='Raw cumulative engine hours returned by Castlematic API.\n'
             'Example: "405:14:42" (HH:MM:SS)\n'
             'This is the TOTAL lifetime engine hours, not daily run time.',
    )
    api_last_seen = fields.Char(
        string='API Last Seen',
        readonly=True,
        help='last_message_time.text from API — when vehicle last reported to Castlematic.',
    )
    api_latitude = fields.Float(
        string='API Latitude',
        digits=(10, 7),
        readonly=True,
        help='Vehicle latitude at last GPS report.',
    )
    api_longitude = fields.Float(
        string='API Longitude',
        digits=(10, 7),
        readonly=True,
        help='Vehicle longitude at last GPS report.',
    )
    api_unit_id = fields.Integer(
        string='Castlematic Unit ID',
        readonly=True,
        help='unit_id from the API response — confirms which Castlematic '
             'device produced this data. Useful for multi-vehicle group calls.',
    )
