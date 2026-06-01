# -*- coding: utf-8 -*-
"""
fleet_api_service.py  —  fleet_api module

Two Castlematic API integrations:

  API-1  fetch_live_odometers()     cron every 5 min
         Reads km / hr / fe_hr / be_hr meter values and updates
         fleet.asset.odometer records on each matching vehicle.

  API-2  fetch_unit_report()        cron daily
         Reads yesterday's summary (distance, hours, fuel) and
         creates / updates fleet.log.sheet records (one per vehicle per day).

Fixes from original:
  - Typo  FlletAPIService  →  FleetAPIService
  - record_count was always 0  →  now correctly counted and stored
  - API key was hardcoded in XML  →  read from ir.config_parameter
  - API-2 was writing to fleet.fuel.log  →  changed to fleet.log.sheet
"""

import requests
import json
import logging
from datetime import datetime, time, timedelta
import pytz

from odoo import models, api, fields, _

_logger = logging.getLogger(__name__)


class FleetAPIService(models.Model):
    _name = 'fleet.api.service'
    _description = 'Fleet API Service'
    _order = 'id desc'

    name = fields.Char(string='Name')
    api_type = fields.Selection([
        ('api1_odometer', 'API-1: Live Odometers'),
        ('api2_logsheet', 'API-2: Daily Log Sheet'),
    ], string='API Type')
    last_sync_datetime = fields.Datetime(string='Last Synced')
    next_sync_datetime = fields.Datetime(string='Next Sync')
    record_count = fields.Integer(string='Records Processed')
    status = fields.Selection([
        ('failed', 'Failed'),
        ('success', 'Success'),
    ], string='Status')

    # ─────────────────────────────────────────────
    # CONFIG HELPERS
    # ─────────────────────────────────────────────

    def _get_param(self, key, default=''):
        return self.env['ir.config_parameter'].sudo().get_param(key, default)

    def _get_headers(self):
        return {
            'accept': 'application/json',
            'Content-Type': 'application/json',
            'x-api-key': self._get_param('fleet.api_key'),
        }

    def _write_log(self, url, payload, response_text,
                   status_code, status, api_type='general'):
        self.env['fleet.api.log'].create({
            'name': f'API Call [{api_type}]',
            'api_type': api_type,
            'request_url': url,
            'request_payload': (
                json.dumps(payload)
                if isinstance(payload, dict)
                else str(payload)
            ),
            'response': response_text,
            'status_code': status_code,
            'state': status,
        })

    # ─────────────────────────────────────────────
    # API-1 : LIVE ODOMETER SYNC  (every 5 minutes)
    # ─────────────────────────────────────────────

    @api.model
    def fetch_live_odometers(self):
        """
        Fetches live meter readings from Castlematic and updates
        fleet.asset.odometer records for each vehicle.
        Triggered by cron every 5 minutes.
        """
        url = self._get_param(
            'fleet.api_url_odometer',
            'https://erp.castlematic.com/api/unit/odometer'
        )
        payload = {}
        status = 'failed'
        response_text = ''
        status_code = 0
        record_count = 0

        _logger.info('API-1: Fetching live odometers...')

        try:
            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=30,
            )
            status_code = response.status_code
            response_text = response.text

            if status_code == 200:
                data = response.json().get('data', [])
                _logger.info('API-1: %s records received', len(data))
                record_count = self._process_odometer_data(data)
                status = 'success'

        except Exception as e:
            response_text = str(e)
            _logger.error('API-1 error: %s', e)

        self._write_log(url, payload, response_text,
                        status_code, status, 'api1_odometer')
        # FIXED: record_count now correctly stored
        self.create([{
            'name': 'API-1 Odometer Sync',
            'api_type': 'api1_odometer',
            'status': status,
            'record_count': record_count,
            'last_sync_datetime': fields.Datetime.now(),
        }])
        return True

    def _process_odometer_data(self, data):
        """
        For each API-1 row:
          1. Match vehicle by grouping_sensor
          2. For each meter field (km, hr, fe_hr, be_hr):
             - Find the fleet.asset.odometer line for that type
             - If exists and value changed → action_update_from_api()
             - If not exists but type is selected on vehicle → auto-create
          3. Update vehicle.odometer if the meter is primary
        Returns record_count (int).
        """
        fleet_obj = self.env['fleet.vehicle']
        odometer_obj = self.env['fleet.asset.odometer']
        type_obj = self.env['fleet.odometer.type']
        record_count = 0

        # API field name → odometer type code
        METER_MAP = {
            'km_meter': 'km',
            'hr_meter': 'hr',
            'fe_hr_meter': 'fe_hr',
            'be_hr_meter': 'be_hr',
        }

        for row in data:
            grouping = row.get('grouping')
            vehicle = fleet_obj.search(
                [('grouping_sensor', '=', grouping)], limit=1
            )
            if not vehicle:
                self._write_log(
                    'API-1 Vehicle Lookup', grouping,
                    'Vehicle not found', 404, 'failed', 'api1_odometer'
                )
                continue

            for api_field, type_code in METER_MAP.items():
                raw = row.get(api_field)
                if raw is None:
                    continue
                new_value = self._to_float(raw)

                otype = type_obj.search(
                    [('code', '=', type_code)], limit=1
                )
                if not otype:
                    continue

                meter = odometer_obj.search([
                    ('vehicle_id', '=', vehicle.id),
                    ('odometer_type_id', '=', otype.id),
                ], limit=1)

                if meter:
                    if new_value != meter.current_value:
                        meter.action_update_from_api(new_value)
                else:
                    # Auto-create only if this type is selected on the vehicle
                    if otype in vehicle.odometer_type_ids:
                        meter = odometer_obj.create({
                            'vehicle_id': vehicle.id,
                            'odometer_type_id': otype.id,
                            'is_api_driven': True,
                            'current_value': new_value,
                            'last_updated': fields.Datetime.now(),
                        })

                # Update vehicle's primary odometer
                if meter and meter.is_primary:
                    vehicle.sudo().write({
                        'odometer': new_value,
                        'odometer_date': fields.Date.today(),
                    })

            record_count += 1

        return record_count

    # ─────────────────────────────────────────────
    # API-2 : DAILY SUMMARY → LOG SHEET  (daily)
    # ─────────────────────────────────────────────

    @api.model
    def fetch_unit_report(self):
        """
        Fetches yesterday's summary from Castlematic and creates
        fleet.log.sheet records (one per vehicle per day).
        Triggered by cron daily.

        CHANGED from original:
          Was writing to fleet.fuel.log — now writes to fleet.log.sheet.
        """
        url = self._get_param(
            'fleet.api_url',
            'https://erp.castlematic.com/api/unit/report'
        )
        user_tz = self.env.user.tz or 'UTC'
        tz = pytz.timezone(user_tz)
        today = datetime.now(tz).date()
        yesterday = today - timedelta(days=1)

        from_dt = tz.localize(
            datetime.combine(yesterday, time(0, 0, 0))
        )
        to_dt = tz.localize(
            datetime.combine(yesterday, time(23, 59, 59))
        )
        payload = {
            'from_time': int(from_dt.timestamp()),
            'to_time': int(to_dt.timestamp()),
        }

        status = 'failed'
        response_text = ''
        status_code = 0
        record_count = 0

        _logger.info('API-2: Fetching daily summary for %s', yesterday)

        try:
            response = requests.post(
                url,
                headers=self._get_headers(),
                json=payload,
                timeout=30,
            )
            status_code = response.status_code
            response_text = response.text

            if status_code == 200:
                data = response.json().get('data', [])
                _logger.info('API-2: %s records received', len(data))
                record_count = self.process_fleet_data(data, yesterday)
                status = 'success'

        except Exception as e:
            response_text = str(e)
            _logger.error('API-2 error: %s', e)

        self._write_log(url, payload, response_text,
                        status_code, status, 'api2_logsheet')
        # FIXED: record_count now correctly stored
        self.create([{
            'name': f'API-2 Log Sheet ({yesterday})',
            'api_type': 'api2_logsheet',
            'status': status,
            'record_count': record_count,
            'last_sync_datetime': fields.Datetime.now(),
        }])
        return True

    def process_fleet_data(self, data, log_date=None):
        """
        Creates or updates fleet.log.sheet records.

        Rules:
          - If log sheet already exists for vehicle + date
            and is still DRAFT  → update it
          - If confirmed / done  → skip (respect user edits)
          - If not found  → create new

        Returns record_count (int).
        """
        fleet_obj = self.env['fleet.vehicle']
        log_sheet_obj = self.env['fleet.log.sheet']
        record_count = 0

        if not log_date:
            log_date = fields.Date.today()

        for row in data:
            grouping = row.get('grouping')
            vehicle = fleet_obj.search(
                [('grouping_sensor', '=', grouping)], limit=1
            )
            if not vehicle:
                self._write_log(
                    'API-2 Vehicle Lookup', grouping,
                    'Vehicle not found', 404, 'failed', 'api2_logsheet'
                )
                continue

            # Parse API values
            running_hours = self._to_hours(row.get('engine_run_time', '0:00:00'))
            fuel_issued = self._to_float(row.get('fuel_consumed', ''))
            fuel_efficiency = self._to_float(row.get('mileage', ''))
            productivity = self._to_float(row.get('distance_travelled', ''))

            # Derive start/end hour from running hours (shift start = 07:00)
            start_hour = 7.0
            end_hour = round(start_hour + running_hours, 4)

            log_vals = {
                'vehicle_id': vehicle.id,
                'date': log_date,
                'driver_id': (
                    vehicle.current_driver_id.id
                    if vehicle.current_driver_id else False
                ),
                'project_id': (
                    vehicle.project_id.id
                    if vehicle.project_id else False
                ),
                'start_hour': start_hour,
                'end_hour': end_hour,
                'fuel_issued': fuel_issued,
                'fuel_efficiency': fuel_efficiency,
                'productivity': productivity,
                'remarks': f'Auto-created by API-2 for {log_date}',
            }

            existing = log_sheet_obj.search([
                ('vehicle_id', '=', vehicle.id),
                ('date', '=', log_date),
            ], limit=1)

            if existing:
                if existing.state == 'draft':
                    existing.write(log_vals)
            else:
                log_sheet_obj.create(log_vals)

            record_count += 1

        return record_count

    # ─────────────────────────────────────────────
    # UTILS
    # ─────────────────────────────────────────────

    @staticmethod
    def _to_float(value):
        """Convert API string value to float safely."""
        if not value:
            return 0.0
        try:
            return float(str(value).split()[0])
        except (ValueError, IndexError):
            return 0.0

    @staticmethod
    def _to_hours(val):
        """Convert HH:MM:SS string to decimal hours."""
        try:
            parts = str(val).split(':')
            h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
            return h + (m / 60) + (s / 3600)
        except Exception:
            return 0.0
