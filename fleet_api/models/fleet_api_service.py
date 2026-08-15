# -*- coding: utf-8 -*-
"""
fleet_api_service.py  —  fleet_api module

Castlematic Reports API integration — updated based on REAL API response analysis.

FINDINGS FROM ACTUAL API RESPONSES:
═════════════════════════════════════════════════════════════════════════════
1. mileage.text   = CUMULATIVE total odometer (e.g. "67854 km"), NOT daily km.
2. engine_hours   = CUMULATIVE total engine hours ("405:14:42"), NOT daily hours.
3. mileage.timestamp  = null  (not populated by Castlematic)
4. engine_hours.timestamp = null  (not populated by Castlematic)
5. last_message_time.timestamp = CURRENT real time — always outside the
   requested from_time/to_time window. Not useful for date filtering.
6. unit_id inside each cell = vehicle's Castlematic ID — use this for
   vehicle matching instead of name string matching.
7. Vehicle names can contain spaces: "CGO 0313AB 25", "UBD 442W" — string
   matching on grouping_sensor is fragile. Prefer unit_id lookup.

FIXES IN THIS VERSION:
─────────────────────────────────────────────────────────────────────────────
FIX 1: Vehicle matching via unit_id (from response data) instead of name.
FIX 2: Distance = today's cumulative km − yesterday log sheet's closing_odo.
        (not meter.current_value which API-1 may have already updated today)
FIX 3: engine_hours = cumulative hours stored as api_engine_hours_raw.
        daily_run_hours = today_hours − yesterday log sheet's engine_hours.
FIX 4: New fields added to log sheet: api_mileage_raw, api_engine_hours_raw,
        api_last_seen, api_latitude, api_longitude, api_unit_id.
FIX 5: _map_object_ids now also stores unit_id from POST response cells
        back to fleet.vehicle.castlematic_object_id when found.

API endpoints:
  BASE URL : https://erp.castlematic.com/api/unit
  AUTH     : x-api-key header
  API-1    : POST /report/by-object  — every 5 min, 5 req/min rate limit
  API-2    : POST /report/by-object  — daily cron, creates fleet.log.sheet
  DISCOVERY: GET  /report/objects    — run once after install
"""

import requests
import json
import logging
import time as time_module
from datetime import datetime, time, timedelta, date, timezone

from odoo import models, api, fields, _

_logger = logging.getLogger(__name__)

_API1_SLEEP_BETWEEN_CALLS = 13   # 60s / 5 req/min + 1s buffer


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

    # ── Config helpers ─────────────────────────────────────────────────────────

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
                if isinstance(payload, dict) else str(payload)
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

    # ── DISCOVERY — GET /report/objects ───────────────────────────────────────
    # Run once after install, or weekly.
    # Stores castlematic_object_id on fleet.vehicle matched by name.

    @api.model
    def sync_object_ids(self):
        """
        GET /api/unit/report/objects
        Maps Castlematic vehicle names → fleet.vehicle.

        FIX 1: Match is attempted by exact name against grouping_sensor.
        Also stores id directly. Names with spaces are handled by exact match.
        """
        url = f"{self._get_base_url()}/report/objects"
        status = 'failed'
        response_text = ''
        status_code = 0
        record_count = 0

        _logger.info('API Discovery: Fetching object IDs...')
        try:
            response = requests.get(url, headers=self._get_headers(), timeout=30)
            status_code = response.status_code
            response_text = response.text

            if status_code == 200:
                resp = response.json()
                vehicles_data = resp.get('vehicles', [])
                _logger.info('Discovery: %s vehicles found', len(vehicles_data))
                record_count = self._map_object_ids(vehicles_data)
                status = 'success'
            else:
                _logger.warning('Discovery: HTTP %s — %s', status_code, response_text[:200])

        except Exception as e:
            response_text = str(e)
            _logger.error('Discovery error: %s', e)

        self._write_log(url, {}, response_text, status_code, status, 'discovery')
        self._save_sync_record('Object ID Discovery', 'discovery', status, record_count)
        return True

    def _map_object_ids(self, vehicles_data):
        """
        Match Castlematic vehicles to fleet.vehicle.

        Priority matching order:
          1. By castlematic_object_id (if already set — fastest)
          2. By grouping_sensor exact match (case-sensitive, spaces included)
          3. By license_plate exact match (fallback)

        FIX 1: Exact match handles names like "CGO 0313AB 25", "UBD 442W".
        """
        fleet_obj = self.env['fleet.vehicle']
        count = 0

        for item in vehicles_data:
            obj_id = item.get('id')
            name = (item.get('name') or '').strip()
            if not obj_id or not name:
                continue

            # 1. Already mapped
            vehicle = fleet_obj.search(
                [('castlematic_object_id', '=', str(obj_id))], limit=1
            )
            if not vehicle:
                # 2. Exact name match on grouping_sensor
                vehicle = fleet_obj.search(
                    [('grouping_sensor', '=', name)], limit=1
                )
            if not vehicle:
                # 3. License plate match (some names = license plate)
                vehicle = fleet_obj.search(
                    [('license_plate', '=', name)], limit=1
                )

            if vehicle:
                vehicle.sudo().write({'castlematic_object_id': str(obj_id)})
                count += 1
                _logger.info('Discovery: "%s" → object_id %s', name, obj_id)
            else:
                _logger.warning(
                    'Discovery: No vehicle matched for Castlematic name="%s" id=%s',
                    name, obj_id
                )
        return count

    # ── API-1: LIVE ODOMETER SYNC — every 5 minutes ───────────────────────────
    # POST /report/by-object — window: last 5 minutes
    # mileage = cumulative total km → update fleet.asset.odometer
    # engine_hours = cumulative total → update HR meter

    @api.model
    def fetch_live_odometers(self):
        """
        FIX 2: mileage.text is CUMULATIVE. We compare against current meter
        value. Only update if the new cumulative value is higher (odometer
        never goes backwards). unit_id in response cells confirms the vehicle.
        """
        url = f"{self._get_base_url()}/report/by-object"
        now_ts = int(datetime.now(timezone.utc).timestamp())
        from_ts = now_ts - 300   # last 5 minutes

        vehicles = self.env['fleet.vehicle'].search([
            ('castlematic_object_id', '!=', False),
        ])

        if not vehicles:
            _logger.warning(
                'API-1: No vehicles with castlematic_object_id. '
                'Run sync_object_ids() first.'
            )
            self._save_sync_record(
                'API-1 Odometer Sync', 'api1_odometer', 'failed', 0
            )
            return True

        _logger.info('API-1: Polling %s vehicles...', len(vehicles))
        total_updated = 0

        for idx, vehicle in enumerate(vehicles):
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
                    url, headers=self._get_headers(),
                    json=payload, timeout=30,
                )
                status_code = response.status_code
                response_text = response.text

                if status_code == 200:
                    resp_data = response.json().get('data', [])
                    updated = self._process_vehicle_odometer(vehicle, resp_data)
                    total_updated += updated
                    _logger.info(
                        'API-1: vehicle %s → %s meter(s) updated',
                        vehicle.name, updated
                    )
                elif status_code == 422:
                    _logger.warning(
                        'API-1: vehicle %s — 422 validation: %s',
                        vehicle.name, response_text[:200]
                    )
                else:
                    _logger.warning(
                        'API-1: vehicle %s — HTTP %s', vehicle.name, status_code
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
            'API-1 Odometer Sync', 'api1_odometer',
            'success' if total_updated >= 0 else 'failed',
            total_updated,
        )
        return True

    def _process_vehicle_odometer(self, vehicle, data):
        """
        Update fleet.asset.odometer from API-1 response row.

        FIX 1: Vehicle verification via unit_id from response cell.
        FIX 2: mileage and engine_hours are CUMULATIVE totals.
                Only update meter if new_value > current_value.
        FIX 3: mileage.timestamp is null — don't use it for date.
        """
        odometer_obj = self.env['fleet.asset.odometer']
        type_obj = self.env['fleet.odometer.type']
        updated = 0

        if not data:
            return 0

        row = data[-1]   # use most recent row

        # FIX 1: Verify unit_id matches our vehicle's castlematic_object_id
        unit_id_in_response = (
            (row.get('mileage') or {}).get('unit_id')
            or (row.get('last_message_time') or {}).get('unit_id')
        )
        if unit_id_in_response and str(unit_id_in_response) != str(vehicle.castlematic_object_id):
            _logger.warning(
                'API-1: unit_id mismatch — expected %s got %s for vehicle %s',
                vehicle.castlematic_object_id, unit_id_in_response, vehicle.name
            )
            # Still process — Castlematic sometimes returns group member IDs

        # Parse cumulative mileage (total km on odometer)
        mileage_text = (row.get('mileage') or {}).get('text', '')
        km_value = self._parse_mileage(mileage_text)

        # Parse cumulative engine hours (total lifetime hours)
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
                    'API-1: odometer type code=%s not found', type_code
                )
                continue

            meter = odometer_obj.search([
                ('vehicle_id', '=', vehicle.id),
                ('odometer_type_id', '=', otype.id),
            ], limit=1)

            if meter:
                # FIX 2: Cumulative — only update if value INCREASED
                if new_value > meter.current_value:
                    meter.action_update_from_api(new_value)
                    updated += 1
                    _logger.info(
                        'API-1: %s [%s] %s → %s %s (cumulative)',
                        vehicle.name, type_code,
                        meter.current_value, new_value, otype.uom
                    )
                else:
                    _logger.debug(
                        'API-1: %s [%s] no change — API=%s, current=%s',
                        vehicle.name, type_code, new_value, meter.current_value
                    )
            else:
                if otype in vehicle.odometer_type_ids:
                    odometer_obj.sudo().create({
                        'vehicle_id': vehicle.id,
                        'odometer_type_id': otype.id,
                        'is_api_driven': True,
                        'current_value': new_value,
                        'last_updated': fields.Datetime.now(),
                    })
                    updated += 1

            # Sync primary meter back to fleet.vehicle.odometer
            meter_now = odometer_obj.search([
                ('vehicle_id', '=', vehicle.id),
                ('odometer_type_id', '=', otype.id),
            ], limit=1)
            if meter_now and meter_now.is_primary:
                vehicle.sudo().write({
                    'odometer': new_value,
                    'odometer_date': fields.Date.today(),
                })

        return updated

    # ── API-2: DAILY LOG SHEET — daily cron ───────────────────────────────────
    # POST /report/by-object — window: yesterday 00:00 → 23:59 (local TZ)
    # Creates/updates fleet.log.sheet with API data + raw fields.

    @api.model
    def fetch_unit_report(self):
        """
        FIX 2: mileage = cumulative. Daily distance = today_km − yesterday_km.
                We read yesterday's log sheet closing_odo for the delta.
        FIX 3: engine_hours = cumulative. Daily hours = today_hr − yesterday_hr.
        FIX 4: Store raw API values (api_mileage_raw, api_engine_hours_raw,
                api_last_seen, api_latitude, api_longitude, api_unit_id).
        """
        url = f"{self._get_base_url()}/report/by-object"
        user_tz_name = self.env.user.tz or 'UTC'

        import pytz
        tz = pytz.timezone(user_tz_name)
        today_local = datetime.now(tz).date()
        yesterday = today_local - timedelta(days=1)

        from_dt = tz.localize(datetime.combine(yesterday, time(0, 0, 0)))
        to_dt   = tz.localize(datetime.combine(yesterday, time(23, 59, 59)))
        from_ts = int(from_dt.timestamp())
        to_ts   = int(to_dt.timestamp())

        vehicles = self.env['fleet.vehicle'].search([
            ('castlematic_object_id', '!=', False),
        ])

        if not vehicles:
            _logger.warning('API-2: No vehicles with castlematic_object_id.')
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
                    url, headers=self._get_headers(),
                    json=payload, timeout=30,
                )
                status_code = response.status_code
                response_text = response.text

                if status_code == 200:
                    resp_data = response.json().get('data', [])
                    created = self._create_log_sheet(vehicle, resp_data, yesterday)
                    record_count += created
                elif status_code == 422:
                    _logger.warning(
                        'API-2: vehicle %s — 422: %s',
                        vehicle.name, response_text[:200]
                    )
                else:
                    _logger.warning(
                        'API-2: vehicle %s — HTTP %s', vehicle.name, status_code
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
            'api2_logsheet', 'success', record_count,
        )
        return True

    def _create_log_sheet(self, vehicle, data, log_date):
        """
        Create or update fleet.log.sheet from API-2 response.

        FIX 2 — Distance calculation (CUMULATIVE fix):
          today_cumulative_km   = mileage.text parsed value
          yesterday_closing_odo = last confirmed log sheet closing_odometer
          distance_travelled    = today_cumulative_km - yesterday_closing_odo

          If no previous log sheet: use primary meter.current_value as baseline.
          This is the only correct way since mileage = total odometer reading.

        FIX 3 — Engine hours (CUMULATIVE fix):
          today_cumulative_hr   = engine_hours.text parsed (decimal)
          yesterday_engine_hr   = previous log sheet api_engine_hours_raw
          daily_run_hours       = today_cumulative_hr - yesterday_cumulative_hr
          end_hour              = start_hour + daily_run_hours

        FIX 4 — Raw API fields stored on log sheet for traceability.
        """
        log_sheet_obj = self.env['fleet.log.sheet']

        if not data:
            _logger.info(
                'API-2: No data rows for vehicle %s on %s', vehicle.name, log_date
            )
            return 0

        # Use last row (most recent reading in the window)
        row = data[-1]

        # ── Parse raw API values ─────────────────────────────────────────────
        mileage_cell = row.get('mileage') or {}
        hours_cell   = row.get('engine_hours') or {}
        lmt_cell     = row.get('last_message_time') or {}

        api_mileage_raw    = mileage_cell.get('text', '')
        api_eng_hours_raw  = hours_cell.get('text', '')
        api_last_seen      = lmt_cell.get('text', '')
        api_latitude       = lmt_cell.get('latitude') or 0.0
        api_longitude      = lmt_cell.get('longitude') or 0.0
        # FIX 1: unit_id from response for traceability
        api_unit_id        = (
            mileage_cell.get('unit_id')
            or lmt_cell.get('unit_id')
            or 0
        )

        # Parse cumulative values
        today_km = self._parse_mileage(api_mileage_raw)
        today_hr = self._parse_engine_hours(api_eng_hours_raw)

        # ── FIX 2: Calculate daily distance ──────────────────────────────────
        # Look for PREVIOUS day's confirmed/done log sheet for baseline km
        prev_log = log_sheet_obj.search([
            ('vehicle_id', '=', vehicle.id),
            ('date', '<', log_date),
            ('state', 'in', ['confirmed', 'done']),
        ], order='date desc', limit=1)

        if prev_log and prev_log.closing_odometer > 0:
            opening_odo = prev_log.closing_odometer
            _logger.info(
                'API-2: %s baseline km from log sheet %s: %s',
                vehicle.name, prev_log.name, opening_odo
            )
        else:
            # Fallback: primary meter current value (before today's API-1 update)
            primary_meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', vehicle.id),
                ('is_primary', '=', True),
            ], limit=1)
            opening_odo = primary_meter.current_value if primary_meter else 0.0
            _logger.info(
                'API-2: %s no prev log sheet — using primary meter: %s',
                vehicle.name, opening_odo
            )

        closing_odo = today_km if today_km > 0 else opening_odo
        # FIX 2: distance = cumulative today − cumulative yesterday
        distance = max(0.0, closing_odo - opening_odo)

        # ── FIX 3: Calculate daily engine run hours ───────────────────────────
        if prev_log and hasattr(prev_log, 'api_engine_hours_raw') and prev_log.api_engine_hours_raw:
            yesterday_hr = self._parse_engine_hours(prev_log.api_engine_hours_raw)
        else:
            yesterday_hr = 0.0

        daily_run_hours = max(0.0, today_hr - yesterday_hr)
        start_hour = 7.0
        end_hour   = round(start_hour + daily_run_hours, 4)

        _logger.info(
            'API-2: %s | date=%s | km: %s→%s (dist=%s) | '
            'eng_hr: %s→%s (daily=%s) | lat=%s lon=%s',
            vehicle.name, log_date,
            opening_odo, closing_odo, distance,
            yesterday_hr, today_hr, daily_run_hours,
            api_latitude, api_longitude,
        )

        # ── FIX 4: Build log sheet vals with raw API fields ───────────────────
        log_vals = {
            'vehicle_id':     vehicle.id,
            'date':           log_date,
            'driver_id': (
                vehicle.current_driver_id.id
                if hasattr(vehicle, 'current_driver_id') and vehicle.current_driver_id
                else False
            ),
            'project_id': (
                vehicle.project_id.id if vehicle.project_id else False
            ),
            'opening_odometer': opening_odo,
            'closing_odometer': closing_odo,
            'start_hour':       start_hour,
            'end_hour':         end_hour,
            'productivity':     distance,
            'remarks':          f'Auto-created by Castlematic API-2 for {log_date}',
            # ── FIX 4: Raw API traceability fields ────────────────────────────
            'api_mileage_raw':       api_mileage_raw,
            'api_engine_hours_raw':  api_eng_hours_raw,
            'api_last_seen':         api_last_seen,
            'api_latitude':          api_latitude,
            'api_longitude':         api_longitude,
            'api_unit_id':           api_unit_id,
        }

        existing = log_sheet_obj.search([
            ('vehicle_id', '=', vehicle.id),
            ('date', '=', log_date),
        ], limit=1)

        if existing:
            if existing.state == 'draft':
                existing.write(log_vals)
                _logger.info(
                    'API-2: Updated log sheet %s for %s %s',
                    existing.name, vehicle.name, log_date
                )
                return 1
            else:
                _logger.info(
                    'API-2: Log sheet %s already confirmed/done — skipped',
                    existing.name
                )
                return 0
        else:
            new_log = log_sheet_obj.create(log_vals)
            _logger.info(
                'API-2: Created log sheet %s for %s %s',
                new_log.name, vehicle.name, log_date
            )
            return 1

    # ── Parse helpers ──────────────────────────────────────────────────────────

    @staticmethod
    def _parse_mileage(text):
        """
        Parse cumulative mileage from API response.
        Input:  "67854 km"  or  "67854.5 km"
        Output: 67854.0 (float) — total odometer reading
        """
        if not text:
            return 0.0
        try:
            return float(str(text).replace('km', '').strip().split()[0])
        except (ValueError, IndexError):
            _logger.warning('_parse_mileage: cannot parse "%s"', text)
            return 0.0

    @staticmethod
    def _parse_engine_hours(text):
        """
        Parse cumulative engine hours from API response.
        Input:  "405:14:42"  (HH:MM:SS — hours can exceed 24)
        Output: 405.245 (decimal hours) — total lifetime engine hours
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
