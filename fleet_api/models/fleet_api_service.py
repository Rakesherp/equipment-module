# -*- coding: utf-8 -*-
"""
fleet_api_service.py  —  fleet_api module

Castlematic API integrations — updated to new API spec (June 2026 PDF):

  BASE URL : https://erp.castlematic.com/api/unit
  AUTH     : x-api-key header

  API-1  fetch_live_odometers()         cron every 5 min
         POST /api/unit/report/by-object
         Reads mileage (km) and engine_hours for each vehicle.
         Stores opening_odometer (previous value) before writing new value.
         Rate limit: 5 req/min — we sleep between calls.

  API-2  fetch_unit_report()            cron daily
         Same endpoint — POST /api/unit/report/by-object
         Reads yesterday's full window (00:00 → 23:59) per vehicle.
         Creates/updates fleet.log.sheet (one per vehicle per day).

  DISCOVERY  sync_object_ids()          run once (or scheduled weekly)
         GET /api/unit/report/objects
         Fetches all vehicle IDs from Castlematic and stores them
         as castlematic_object_id on fleet.vehicle.

New vs old API mapping:
  OLD (assumed):  /api/unit/odometer  — no body, unknown format
  NEW (PDF spec): POST /api/unit/report/by-object
                  { object_id, from_time, to_time }
                  Response: { data: [{ grouping, mileage: {text},
                                       engine_hours: {text},
                                       last_message_time: {timestamp} }] }

  mileage.text      = "224615 km"   → strip " km" → float
  engine_hours.text = "5587:08:08"  → HH:MM:SS    → decimal hours
"""

import requests
import json
import logging
import time as time_module
from datetime import datetime, time, timedelta, date
import pytz

from odoo import models, api, fields, _

_logger = logging.getLogger(__name__)

# Castlematic rate limit: 5 req/min for /report/by-object
# We wait this many seconds between consecutive calls to stay safe
_API1_SLEEP_BETWEEN_CALLS = 13   # 60s / 5 = 12s, add 1s buffer


class FleetAPIService(models.Model):
    _name = 'fleet.api.service'
    _description = 'Fleet API Service'
    _order = 'id desc'

    name = fields.Char(string='Name')
    api_type = fields.Selection([
        ('api1_odometer', 'API-1: Live Odometers'),
        ('api2_logsheet', 'API-2: Daily Log Sheet'),
        ('discovery',     'Object ID Discovery'),
    ], string='API Type')
    last_sync_datetime = fields.Datetime(string='Last Synced')
    next_sync_datetime = fields.Datetime(string='Next Sync')
    record_count = fields.Integer(string='Records Processed')
    status = fields.Selection([
        ('failed',  'Failed'),
        ('success', 'Success'),
    ], string='Status')

    # ─────────────────────────────────────────────
    # CONFIG HELPERS
    # ─────────────────────────────────────────────

    def _get_param(self, key, default=''):
        return self.env['ir.config_parameter'].sudo().get_param(key, default)

    def _get_base_url(self):
        return self._get_param(
            'fleet.api_base_url',
            'https://erp.castlematic.com/api/unit'
        ).rstrip('/')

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

    def _save_sync_record(self, name, api_type, status, record_count):
        self.create([{
            'name': name,
            'api_type': api_type,
            'status': status,
            'record_count': record_count,
            'last_sync_datetime': fields.Datetime.now(),
        }])

    # ─────────────────────────────────────────────
    # DISCOVERY — GET /report/objects
    # Run once after install, or weekly via cron.
    # Fetches all Castlematic vehicle IDs and stores them
    # on fleet.vehicle.castlematic_object_id.
    # ─────────────────────────────────────────────

    @api.model
    def sync_object_ids(self):
        """
        GET /api/unit/report/objects
        Maps Castlematic vehicle names → fleet.vehicle via grouping_sensor.
        Stores castlematic_object_id on the vehicle record.
        Run this once after setup, then vehicles can be polled by object_id.
        """
        url = f"{self._get_base_url()}/report/objects"
        status = 'failed'
        response_text = ''
        status_code = 0
        record_count = 0

        _logger.info('API Discovery: Fetching object IDs...')
        try:
            response = requests.get(
                url,
                headers=self._get_headers(),
                timeout=30,
            )
            status_code = response.status_code
            response_text = response.text

            if status_code == 200:
                resp = response.json()
                vehicles_data = resp.get('vehicles', [])
                _logger.info('Discovery: %s vehicles found', len(vehicles_data))
                record_count = self._map_object_ids(vehicles_data)
                status = 'success'
            else:
                _logger.warning('Discovery: HTTP %s', status_code)

        except Exception as e:
            response_text = str(e)
            _logger.error('Discovery error: %s', e)

        self._write_log(url, {}, response_text, status_code, status, 'discovery')
        self._save_sync_record('Object ID Discovery', 'discovery', status, record_count)
        return True

    def _map_object_ids(self, vehicles_data):
        """
        Match Castlematic vehicle names to fleet.vehicle via grouping_sensor.
        Stores object_id on the vehicle.

        API response format:
          { vehicles: [ {id: 123, name: "TRK-1001"}, ... ] }
        """
        fleet_obj = self.env['fleet.vehicle']
        count = 0
        for item in vehicles_data:
            obj_id = item.get('id')
            name = item.get('name', '')
            if not obj_id:
                continue
            vehicle = fleet_obj.search(
                [('grouping_sensor', '=', name)], limit=1
            )
            if vehicle:
                vehicle.sudo().write({'castlematic_object_id': obj_id})
                count += 1
                _logger.info(
                    'Discovery: vehicle %s → object_id %s', name, obj_id
                )
            else:
                _logger.warning(
                    'Discovery: no vehicle with grouping_sensor=%s', name
                )
        return count

    # ─────────────────────────────────────────────
    # API-1 : LIVE ODOMETER SYNC  (every 5 minutes)
    # POST /api/unit/report/by-object
    # Window: last 5 minutes (from_time = now-300, to_time = now)
    # Rate: 5 req/min → sleep between calls
    # ─────────────────────────────────────────────

    @api.model
    def fetch_live_odometers(self):
        """
        For each vehicle with a castlematic_object_id:
          - POST /api/unit/report/by-object  {object_id, from_time, to_time}
          - Parse mileage.text → km value
          - Parse engine_hours.text → decimal hours
          - Store opening_odometer (old current_value) BEFORE updating
          - Update fleet.asset.odometer via action_update_from_api()
          - Respects 5 req/min rate limit
        """
        url = f"{self._get_base_url()}/report/by-object"
        now_ts = int(datetime.utcnow().timestamp())
        from_ts = now_ts - 300   # last 5 minutes

        vehicles = self.env['fleet.vehicle'].search([
            ('castlematic_object_id', '!=', False),
        ])

        if not vehicles:
            _logger.warning(
                'API-1: No vehicles with castlematic_object_id found. '
                'Run sync_object_ids() first.'
            )
            self._save_sync_record(
                'API-1 Odometer Sync', 'api1_odometer', 'failed', 0
            )
            return True

        _logger.info('API-1: Polling %s vehicles...', len(vehicles))
        total_updated = 0

        for idx, vehicle in enumerate(vehicles):
            # Rate limit: sleep between calls (except first)
            if idx > 0:
                time_module.sleep(_API1_SLEEP_BETWEEN_CALLS)

            object_id = int(vehicle.castlematic_object_id)
            payload = {
                'object_id': object_id,
                'from_time': from_ts,
                'to_time': now_ts,
            }
            status_code = 0
            response_text = ''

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
                    resp_data = response.json().get('data', [])
                    updated = self._process_vehicle_odometer(
                        vehicle, resp_data
                    )
                    total_updated += updated
                    _logger.info(
                        'API-1: vehicle %s → %s meter(s) updated',
                        vehicle.name, updated
                    )
                elif status_code == 422:
                    # 422 = time window validation error (>48h or to <= from)
                    _logger.warning(
                        'API-1: vehicle %s — 422 validation error: %s',
                        vehicle.name, response_text
                    )
                else:
                    _logger.warning(
                        'API-1: vehicle %s — HTTP %s',
                        vehicle.name, status_code
                    )

            except Exception as e:
                response_text = str(e)
                _logger.error('API-1 vehicle %s error: %s', vehicle.name, e)

            self._write_log(
                url, payload, response_text,
                status_code,
                'success' if status_code == 200 else 'failed',
                'api1_odometer'
            )

        self._save_sync_record(
            'API-1 Odometer Sync',
            'api1_odometer',
            'success' if total_updated >= 0 else 'failed',
            total_updated,
        )
        return True

    def _process_vehicle_odometer(self, vehicle, data):
        """
        Process the response rows for a single vehicle.

        New API response row:
          {
            grouping:          "TRK-1001",
            last_message_time: { text: "...", timestamp: 1748953200,
                                  latitude: 11.xx, longitude: 79.xx, unit_id: 123 },
            mileage:           { text: "224615 km", ... },
            engine_hours:      { text: "5587:08:08", ... }
          }

        Meter mapping:
          mileage.text       → KM meter  (strip " km")
          engine_hours.text  → HR meter  (HH:MM:SS → decimal)

        Opening odometer = current meter.current_value BEFORE update.
        This is automatically preserved in fleet.asset.odometer.history
        (previous_value column) by action_update_from_api().
        """
        odometer_obj = self.env['fleet.asset.odometer']
        type_obj = self.env['fleet.odometer.type']
        updated = 0

        if not data:
            return 0

        # Use last row if multiple (most recent reading)
        row = data[-1]

        # Parse mileage → KM meter
        mileage_text = (row.get('mileage') or {}).get('text', '')
        km_value = self._parse_mileage(mileage_text)

        # Parse engine hours → HR meter
        hours_text = (row.get('engine_hours') or {}).get('text', '')
        hr_value = self._parse_engine_hours(hours_text)

        meter_updates = []
        if km_value > 0:
            meter_updates.append(('km', km_value))
        if hr_value > 0:
            meter_updates.append(('hr', hr_value))

        for type_code, new_value in meter_updates:
            otype = type_obj.search([('code', '=', type_code)], limit=1)
            if not otype:
                _logger.warning(
                    'API-1: odometer type code=%s not found in system', type_code
                )
                continue

            meter = odometer_obj.search([
                ('vehicle_id', '=', vehicle.id),
                ('odometer_type_id', '=', otype.id),
            ], limit=1)

            if meter:
                # Only update if value actually changed (or increased)
                if new_value != meter.current_value and new_value > 0:
                    # Opening odometer = meter.current_value (before update)
                    # It is stored automatically as fleet.asset.odometer.history
                    # previous_value when action_update_from_api() is called
                    meter.action_update_from_api(new_value)
                    updated += 1
                    _logger.debug(
                        'API-1: %s [%s] %s → %s %s',
                        vehicle.name, type_code,
                        meter.current_value, new_value, otype.uom
                    )
            else:
                # Auto-create meter if type is configured on vehicle
                if otype in vehicle.odometer_type_ids:
                    odometer_obj.sudo().create({
                        'vehicle_id': vehicle.id,
                        'odometer_type_id': otype.id,
                        'is_api_driven': True,
                        'current_value': new_value,
                        'last_updated': fields.Datetime.now(),
                    })
                    updated += 1
                    _logger.info(
                        'API-1: created new meter %s on %s = %s',
                        type_code, vehicle.name, new_value
                    )

            # If this is the primary meter, update vehicle.odometer
            meter = odometer_obj.search([
                ('vehicle_id', '=', vehicle.id),
                ('odometer_type_id', '=', otype.id),
            ], limit=1)
            if meter and meter.is_primary:
                vehicle.sudo().write({
                    'odometer': new_value,
                    'odometer_date': fields.Date.today(),
                })

        return updated

    # ─────────────────────────────────────────────
    # API-2 : DAILY SUMMARY → LOG SHEET  (daily)
    # POST /api/unit/report/by-object
    # Window: yesterday 00:00 → 23:59 (max 24h, well within 48h limit)
    # ─────────────────────────────────────────────

    @api.model
    def fetch_unit_report(self):
        """
        For each vehicle with a castlematic_object_id:
          - POST /api/unit/report/by-object  for yesterday's full day
          - Parse mileage + engine_hours
          - Create or update fleet.log.sheet (one per vehicle per day)
        """
        url = f"{self._get_base_url()}/report/by-object"
        user_tz = self.env.user.tz or 'UTC'
        tz = pytz.timezone(user_tz)
        today_local = datetime.now(tz).date()
        yesterday = today_local - timedelta(days=1)

        from_dt = tz.localize(datetime.combine(yesterday, time(0, 0, 0)))
        to_dt = tz.localize(datetime.combine(yesterday, time(23, 59, 59)))
        from_ts = int(from_dt.timestamp())
        to_ts = int(to_dt.timestamp())

        vehicles = self.env['fleet.vehicle'].search([
            ('castlematic_object_id', '!=', False),
        ])

        if not vehicles:
            _logger.warning(
                'API-2: No vehicles with castlematic_object_id. '
                'Run sync_object_ids() first.'
            )
            self._save_sync_record(
                f'API-2 Log Sheet ({yesterday})',
                'api2_logsheet', 'failed', 0
            )
            return True

        _logger.info(
            'API-2: Fetching daily summary for %s — %s vehicles',
            yesterday, len(vehicles)
        )
        record_count = 0

        for idx, vehicle in enumerate(vehicles):
            if idx > 0:
                time_module.sleep(_API1_SLEEP_BETWEEN_CALLS)

            object_id = int(vehicle.castlematic_object_id)
            payload = {
                'object_id': object_id,
                'from_time': from_ts,
                'to_time': to_ts,
            }
            status_code = 0
            response_text = ''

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
                    resp_data = response.json().get('data', [])
                    created = self._create_log_sheet(
                        vehicle, resp_data, yesterday
                    )
                    record_count += created
                elif status_code == 422:
                    _logger.warning(
                        'API-2: vehicle %s — 422: %s',
                        vehicle.name, response_text
                    )
                else:
                    _logger.warning(
                        'API-2: vehicle %s — HTTP %s',
                        vehicle.name, status_code
                    )

            except Exception as e:
                response_text = str(e)
                _logger.error('API-2 vehicle %s error: %s', vehicle.name, e)

            self._write_log(
                url, payload, response_text,
                status_code,
                'success' if status_code == 200 else 'failed',
                'api2_logsheet'
            )

        self._save_sync_record(
            f'API-2 Log Sheet ({yesterday})',
            'api2_logsheet',
            'success',
            record_count,
        )
        return True

    def _create_log_sheet(self, vehicle, data, log_date):
        """
        Create or update fleet.log.sheet from API-2 daily response.

        Rules:
          - Only update if existing log sheet is in DRAFT
          - Opening odometer = last recorded current_value on the
            vehicle's primary fleet.asset.odometer BEFORE the sync day
          - Running hours parsed from engine_hours.text
        """
        log_sheet_obj = self.env['fleet.log.sheet']

        if not data:
            return 0

        # Aggregate all rows for the day (sum distances, use last hours)
        total_km = 0.0
        total_hr = 0.0
        last_mileage_text = ''
        last_hours_text = ''

        for row in data:
            mileage_text = (row.get('mileage') or {}).get('text', '')
            hours_text = (row.get('engine_hours') or {}).get('text', '')
            if mileage_text:
                last_mileage_text = mileage_text
            if hours_text:
                last_hours_text = hours_text

        # Use the last (most recent) cumulative reading
        if last_mileage_text:
            total_km = self._parse_mileage(last_mileage_text)
        if last_hours_text:
            total_hr = self._parse_engine_hours(last_hours_text)

        # Opening odometer from primary meter
        primary_meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', vehicle.id),
            ('is_primary', '=', True),
        ], limit=1)
        opening_odo = primary_meter.current_value if primary_meter else 0.0

        # Derive distance from km reading if available
        # (opening stored before today's sync; distance = today - opening)
        distance = max(0.0, total_km - opening_odo) if total_km > opening_odo else total_km

        # Shift hours (default shift start 07:00)
        start_hour = 7.0
        end_hour = round(start_hour + total_hr, 4)

        log_vals = {
            'vehicle_id': vehicle.id,
            'date': log_date,
            'driver_id': (
                vehicle.current_driver_id.id
                if hasattr(vehicle, 'current_driver_id')
                and vehicle.current_driver_id else False
            ),
            'project_id': (
                vehicle.project_id.id
                if vehicle.project_id else False
            ),
            'opening_odometer': opening_odo,
            'start_hour': start_hour,
            'end_hour': end_hour,
            'productivity': distance,
            'remarks': f'Auto-created by Castlematic API-2 for {log_date}',
        }

        existing = log_sheet_obj.search([
            ('vehicle_id', '=', vehicle.id),
            ('date', '=', log_date),
        ], limit=1)

        if existing:
            if existing.state == 'draft':
                existing.write(log_vals)
                return 1
            else:
                _logger.info(
                    'API-2: log sheet for %s %s already confirmed/done — skipped',
                    vehicle.name, log_date
                )
                return 0
        else:
            log_sheet_obj.create(log_vals)
            return 1

    # ─────────────────────────────────────────────
    # PARSE HELPERS
    # ─────────────────────────────────────────────

    @staticmethod
    def _parse_mileage(text):
        """
        Parse mileage.text from API response.
        Input:  "224615 km"  or  "224615.5 km"
        Output: 224615.0 (float)
        """
        if not text:
            return 0.0
        try:
            # Strip unit and whitespace, take first token
            return float(str(text).replace('km', '').strip().split()[0])
        except (ValueError, IndexError):
            _logger.warning('_parse_mileage: cannot parse "%s"', text)
            return 0.0

    @staticmethod
    def _parse_engine_hours(text):
        """
        Parse engine_hours.text from API response.
        Input:  "5587:08:08"  (HH:MM:SS — hours can exceed 24)
        Output: 5587.135555... (decimal hours)
        """
        if not text:
            return 0.0
        try:
            parts = str(text).strip().split(':')
            h = int(parts[0])
            m = int(parts[1]) if len(parts) > 1 else 0
            s = int(parts[2]) if len(parts) > 2 else 0
            return h + (m / 60.0) + (s / 3600.0)
        except (ValueError, IndexError):
            _logger.warning('_parse_engine_hours: cannot parse "%s"', text)
            return 0.0

    @staticmethod
    def _to_float(value):
        """Generic string → float conversion."""
        if not value:
            return 0.0
        try:
            return float(str(value).split()[0])
        except (ValueError, IndexError):
            return 0.0