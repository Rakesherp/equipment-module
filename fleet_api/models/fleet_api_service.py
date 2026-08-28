# -*- coding: utf-8 -*-
"""
fleet_api_service.py  —  fleet_api module

Castlematic Reports API integration.

API endpoints:
  BASE URL : https://erp.castlematic.com/api/unit
  AUTH     : x-api-key header

  API-1     : POST /report/by-object   — every 5 min, 5 req/min rate limit
              Live odometer/engine-hour polling, one call per vehicle.
              (Unchanged — this endpoint is not covered by the Castlematic
              "Unit Report API" documentation; response shape confirmed
              separately as cell objects with unit_id/lat/lon.)

  API-2     : GET  /report              — daily cron, ONE call for the whole
              fleet (documented "Unit Report API"). Creates/updates
              fleet.log.sheet. Rows are matched to fleet.vehicle by
              `grouping` (Castlematic's vehicle name/label) against
              fleet.vehicle.grouping_sensor, NOT castlematic_object_id —
              this endpoint does not return object/unit IDs.

  DISCOVERY : GET  /report/objects      — run once after install

── 2026-08-28 UPDATE — API-2 rebuilt against official Castlematic
   "Unit Report API" documentation ───────────────────────────────────────────
  1. Endpoint changed: /report/by-object (per-vehicle POST, cell response,
     cumulative totals) → /report (single GET/POST for entire fleet, flat
     response, PERIOD totals for the requested from_time/to_time window).
  2. No more per-vehicle loop / 13s rate-limit sleep for API-2 — the
     documented endpoint returns all vehicles in one call.
  3. No more cumulative-vs-yesterday delta math — distance_travelled,
     fuel_consumed, engine_run_time etc. are already period values.
  4. Vehicle matching is by `grouping` (Castlematic's vehicle name/label,
     same identifier _map_object_ids already uses), normalized (whitespace/
     hyphens stripped, uppercased) against fleet.vehicle.grouping_sensor —
     NOT license_plate, even though the sample value ("UBH299Y") looks
     plate-shaped.
  5. This endpoint does NOT return latitude/longitude, unit_id, or a
     "last seen" timestamp. Those fields on fleet.log.sheet are left
     untouched by API-2 — confirm with Castlematic whether API-1's
     endpoint still provides them before relying on it for location.
  6. Max time window enforced by the API is 48 hours (172800s) — a single
     day's window is always safe.
  7. On any failure (non-200 response or exception), Fleet Managers
     (fleet_operations_pro.group_fleet_manager) are notified via an
     internal message + a mail.activity on the sync record.
"""

import re
import requests
import json
import logging
import time as time_module
from datetime import datetime, time, timedelta, date, timezone

from odoo import models, api, fields, _

_logger = logging.getLogger(__name__)

_API1_SLEEP_BETWEEN_CALLS = 13   # 60s / 5 req/min + 1s buffer — API-1 only

# HTTP status → human-readable reason, per Castlematic API documentation.
_API_ERROR_REASONS = {
    400: 'Bad Request — invalid JSON format or missing fields.',
    403: 'Forbidden — missing or invalid API key.',
    422: 'Unprocessable Entity — date range exceeds 48 hours or end_time < start_time.',
    429: 'Too Many Requests — rate limit exceeded, retry after 1 minute.',
    500: 'Internal Server Error — upstream Castlematic provider failure.',
}


class FleetAPIService(models.Model):
    _name = 'fleet.api.service'
    _description = 'Fleet API Service'
    _inherit = ['mail.thread']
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
        """Creates the sync log record and RETURNS it (needed so callers can
        message_post / create a mail.activity on it for failure notices)."""
        return self.create([{
            'name': name,
            'api_type': api_type,
            'status': status,
            'record_count': record_count,
            'last_sync_datetime': fields.Datetime.now(),
        }])

    # ── Failure notification ─────────────────────────────────────────────────
    # Notifies Fleet Managers when a cron-driven API call fails outright
    # (non-200 response or exception). Uses the existing Fleet Manager
    # security group — no new email template / SMTP dependency required.

    def _notify_api_failure(self, sync_record, api_type_label, reason):
        managers = self.env.ref(
            'fleet_operations_pro.group_fleet_manager', raise_if_not_found=False
        )
        if not managers:
            _logger.error(
                'Fleet API failure notification skipped — '
                'group_fleet_manager not found. %s: %s', api_type_label, reason
            )
            return

        manager_users = managers.users
        if not manager_users:
            _logger.warning(
                'Fleet API failure notification skipped — '
                'no users assigned to Fleet Manager group. %s: %s',
                api_type_label, reason
            )
            return

        body = _(
            '<p><b>%(api)s failed.</b></p><p>%(reason)s</p>'
            '<p>Check <b>Fleet API Logs</b> for the full request/response.</p>'
        ) % {'api': api_type_label, 'reason': reason}

        # Internal message — visible in Discuss/Inbox, works without SMTP.
        sync_record.message_post(
            body=body,
            partner_ids=manager_users.partner_id.ids,
            subtype_xmlid='mail.mt_comment',
        )

        # Activity — shows on each manager's Activities list until actioned.
        activity_type = self.env.ref(
            'mail.mail_activity_data_warning', raise_if_not_found=False
        ) or self.env.ref('mail.mail_activity_data_todo')
        for user in manager_users:
            self.env['mail.activity'].create({
                'res_model_id': self.env['ir.model']._get(self._name).id,
                'res_id': sync_record.id,
                'activity_type_id': activity_type.id,
                'summary': f'{api_type_label} failed',
                'note': reason,
                'date_deadline': fields.Date.today(),
                'user_id': user.id,
            })

        _logger.error('%s: %s — %s manager(s) notified', api_type_label, reason,
                       len(manager_users))

    # ── DISCOVERY — GET /report/objects ───────────────────────────────────────
    # Run once after install, or weekly.
    # Stores castlematic_object_id on fleet.vehicle matched by name.
    # (Unchanged — used only by API-1.)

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
        sync_record = self._save_sync_record('Object ID Discovery', 'discovery', status, record_count)
        if status != 'success':
            self._notify_api_failure(
                sync_record, 'Object ID Discovery',
                _API_ERROR_REASONS.get(status_code, response_text[:300] or 'Unknown error'),
            )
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
    # (Unchanged — not covered by the Unit Report API documentation.)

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
            sync_record = self._save_sync_record(
                'API-1 Odometer Sync', 'api1_odometer', 'failed', 0
            )
            self._notify_api_failure(
                sync_record, 'API-1 Odometer Sync',
                'No vehicles have a castlematic_object_id set — run Object ID Discovery first.',
            )
            return True

        _logger.info('API-1: Polling %s vehicles...', len(vehicles))
        total_updated = 0
        failed_calls = 0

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
                else:
                    failed_calls += 1
                    _logger.warning(
                        'API-1: vehicle %s — HTTP %s: %s', vehicle.name, status_code,
                        response_text[:200]
                    )

            except Exception as e:
                failed_calls += 1
                response_text = str(e)
                _logger.error('API-1 vehicle %s error: %s', vehicle.name, e)

            self._write_log(
                url, payload, response_text,
                status_code,
                'success' if status_code == 200 else 'failed',
                'api1_odometer'
            )

        overall_status = 'success' if failed_calls < len(vehicles) else 'failed'
        sync_record = self._save_sync_record(
            'API-1 Odometer Sync', 'api1_odometer', overall_status, total_updated,
        )
        if failed_calls:
            self._notify_api_failure(
                sync_record, 'API-1 Odometer Sync',
                f'{failed_calls} of {len(vehicles)} vehicle calls failed. '
                'Check Fleet API Logs for details.',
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
    # GET /report — Castlematic "Unit Report API": ONE call for the whole
    # fleet, window: yesterday 00:00 → 23:59:59 (local TZ), max 48h span.
    # Creates/updates fleet.log.sheet from period totals per vehicle.

    @api.model
    def fetch_unit_report(self):
        """
        Rebuilt against the documented Castlematic "Unit Report API"
        (GET {base}/report). Single fleet-wide call — no per-vehicle
        looping, no rate-limit sleep needed (5 req/min limit, we use 1).

        Response shape (per documentation):
            {
              "from_time": ..., "to_time": ..., "count": N,
              "summary": {...fleet totals...},
              "data": [
                {
                  "grouping": "UBH299Y",              # Castlematic vehicle name
                  "distance_travelled": "51 km",       # PERIOD value
                  "engine_run_time": "2:05:46",         # PERIOD value
                  "initial_fuel_level": "160 l",
                  "filled": "0.00 l",
                  "fuel_consumed": "21 l",
                  "final_fuel_level": "139 l",
                  "mileage": "2.46 km/lt",
                  "total_fillings": "0",
                  "total_thefts": "0",
                  "stolen": "0.00 l"
                }, ...
              ]
            }

        No object_id/unit_id, no latitude/longitude in this response —
        vehicles are matched by `grouping` against grouping_sensor, and
        location fields on fleet.log.sheet are left untouched by this method.
        """
        url = f"{self._get_base_url()}/report"
        user_tz_name = self.env.user.tz or 'UTC'

        import pytz
        tz = pytz.timezone(user_tz_name)
        today_local = datetime.now(tz).date()
        #yesterday = today_local - timedelta(days=1)
        yesterday = today_local
        from_dt = tz.localize(datetime.combine(yesterday, time(0, 0, 0)))
        to_dt   = tz.localize(datetime.combine(yesterday, time(23, 59, 59)))
        from_ts = int(from_dt.timestamp())
        to_ts   = int(to_dt.timestamp())

        # Sanity check against the documented 48h (172800s) max window.
        if (to_ts - from_ts) > 172800:
            _logger.error('API-2: computed window exceeds 48h — aborting.')
            sync_record = self._save_sync_record(
                f'API-2 Log Sheet ({yesterday})', 'api2_logsheet', 'failed', 0
            )
            self._notify_api_failure(
                sync_record, 'API-2 Daily Log Sheet',
                'Computed date window exceeded the API\'s 48-hour limit.',
            )
            return True

        payload = {'from_time': from_ts, 'to_time': to_ts}
        #print('fetch_unit_report payload', payload)
        _logger.info('Fetch_unit_report payload %s', payload)
        status_code = 0
        response_text = ''
        record_count = 0
        unmatched_groupings = []

        _logger.info('API-2: Fetching fleet-wide daily report for %s', yesterday)

        try:
            response = requests.get(
                url, headers=self._get_headers(), json=payload, timeout=30,
            )
            status_code = response.status_code
            response_text = response.text

            if status_code == 200:
                resp_data = response.json()
                rows = resp_data.get('data', [])
                #print('fetch_unit_report data[].grouping ',rows)
                _logger.info('Fetch_unit_report data[].grouping %s', rows)
                vehicle_by_grouping = self._get_vehicle_grouping_lookup()
                #print('vehicle_by_grouping------',vehicle_by_grouping)
                _logger.info('vehicle_by_grouping------====== %s', vehicle_by_grouping)
                for row in rows:
                    vehicle = vehicle_by_grouping.get(
                        self._normalize_grouping(row.get('grouping'))
                    )
                    #print('vehicle----------------',row.get('grouping'),vehicle)
                    _logger.info('vehicle RoW########### %s', vehicle)
                    if not vehicle:
                        unmatched_groupings.append(row.get('grouping'))
                        continue
                    record_count += self._create_log_sheet_from_report_row(
                        vehicle, row, yesterday
                    )

                if unmatched_groupings:
                    _logger.warning(
                        'API-2: %s row(s) had no matching vehicle '
                        'grouping_sensor: %s', len(unmatched_groupings), unmatched_groupings
                    )
            else:
                _logger.warning(
                    'API-2: HTTP %s — %s', status_code, response_text[:300]
                )

        except Exception as e:
            response_text = str(e)
            _logger.error('API-2 error: %s', e)

        overall_status = 'success' if status_code == 200 else 'failed'

        self._write_log(
            url, payload, response_text, status_code, overall_status, 'api2_logsheet'
        )

        sync_name = f'API-2 Log Sheet ({yesterday})'
        if unmatched_groupings:
            sync_name += f' — {len(unmatched_groupings)} unmatched'
        sync_record = self._save_sync_record(
            sync_name, 'api2_logsheet', overall_status, record_count,
        )

        if overall_status != 'success':
            self._notify_api_failure(
                sync_record, 'API-2 Daily Log Sheet',
                _API_ERROR_REASONS.get(status_code, response_text[:300] or 'Unknown error'),
            )
        elif unmatched_groupings:
            # Partial success — surfaced as a lower-severity note, not a
            # full failure notification (the sync itself succeeded).
            _logger.warning(
                'API-2: sync succeeded but %s vehicle(s) could not be '
                'matched — check fleet.vehicle.grouping_sensor values.', len(unmatched_groupings)
            )

        return True

    def _get_vehicle_grouping_lookup(self):
        """Builds a {normalized_grouping_sensor: fleet.vehicle} dict once per
        run, instead of searching per row.

        `grouping` in the Unit Report API response is Castlematic's own
        vehicle name/label — the same identifier already used elsewhere in
        this module (_map_object_ids) via fleet.vehicle.grouping_sensor.
        It is NOT the same as license_plate, even though the sample value
        ("UBH299Y") happens to look plate-shaped.
        """
        vehicles = self.env['fleet.vehicle'].search([('grouping_sensor', '!=', False)])
        lookup = {}
        for v in vehicles:
            lookup[self._normalize_grouping(v.grouping_sensor)] = v
        return lookup

    @staticmethod
    def _normalize_grouping(text):
        """Strips whitespace/hyphens and uppercases for tolerant matching
        against Castlematic's `grouping` value.
        API sample: "UBH299Y". Stored names may contain spaces, e.g.
        "CGO 0313AB 25", "UBD 442W" (see FIX 1 in _map_object_ids)."""
        if not text:
            return ''
        return re.sub(r'[\s\-]+', '', str(text)).upper()

    def _create_log_sheet_from_report_row(self, vehicle, row, log_date):
        """
        Create or update fleet.log.sheet from a Castlematic Unit Report API
        row. All numeric fields in this response are PERIOD values for the
        requested from_time/to_time window (not cumulative totals), so no
        day-over-day delta calculation is needed here.

        NOTE: this response has no latitude/longitude/unit_id/last-seen —
        those fields are intentionally left out of log_vals.
        """
        print('_create_log_sheet_from_report_row',)
        log_sheet_obj = self.env['fleet.log.sheet']

        distance = self._parse_unit_value(row.get('distance_travelled'))
        engine_run_hours = self._parse_engine_hours(row.get('engine_run_time'))
        initial_fuel = self._parse_unit_value(row.get('initial_fuel_level'))
        filled = self._parse_unit_value(row.get('filled'))
        fuel_consumed = self._parse_unit_value(row.get('fuel_consumed'))
        final_fuel_level = self._parse_unit_value(row.get('final_fuel_level'))
        mileage = self._parse_unit_value(row.get('mileage'))
        total_fillings = int(row.get('total_fillings') or 0)
        total_thefts = int(row.get('total_thefts') or 0)
        stolen_fuel = self._parse_unit_value(row.get('stolen'))

        # Opening odometer: previous confirmed/done log sheet's closing value,
        # falling back to the vehicle's primary meter if none exists yet.
        prev_log = log_sheet_obj.search([
            ('vehicle_id', '=', vehicle.id),
            ('date', '<', log_date),
            ('state', 'in', ['confirmed', 'done']),
        ], order='date desc', limit=1)

        if prev_log and prev_log.closing_odometer > 0:
            opening_odo = prev_log.closing_odometer
        else:
            primary_meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', vehicle.id),
                ('is_primary', '=', True),
            ], limit=1)
            opening_odo = primary_meter.current_value if primary_meter else 0.0

        closing_odo = opening_odo + distance

        start_hour = 7.0
        end_hour = round(start_hour + engine_run_hours, 4)

        _logger.info(
            'API-2: %s | date=%s | dist=%s km | fuel: %s→%s (consumed=%s) | '
            'engine_run=%sh | mileage=%s',
            vehicle.name, log_date, distance,
            initial_fuel, final_fuel_level, fuel_consumed,
            engine_run_hours, mileage,
        )

        log_vals = {
            'vehicle_id': vehicle.id,
            'date': log_date,
            'driver_id': (
                vehicle.current_driver_id.id
                if hasattr(vehicle, 'current_driver_id') and vehicle.current_driver_id
                else False
            ),
            'project_id': vehicle.project_id.id if vehicle.project_id else False,
            'opening_odometer': opening_odo,
            'closing_odometer': closing_odo,
            # distance_travelled is compute(store=True) from opening/closing
            # odometer on fleet.log.sheet — not set directly, it will derive
            # to the same value since closing_odo = opening_odo + distance.
            'start_hour': start_hour,
            'end_hour': end_hour,
            'engine_run_time': round(engine_run_hours, 4),
            'initial_fuel': initial_fuel,
            'filled': filled,
            'fuel_consumed': fuel_consumed,
            'final_fuel_level': final_fuel_level,
            'mileage': mileage,
            'total_fillings': total_fillings,
            'total_thefts': total_thefts,
            'stolen_fuel': stolen_fuel,
            'productivity': distance,
            'remarks': f'Auto-created by Castlematic Unit Report API for {log_date}',
            # Traceability: store the raw distance string for audit purposes.
            # NOTE: api_last_seen / api_latitude / api_longitude / api_unit_id
            # are deliberately NOT set here — this endpoint doesn't return
            # them. Do not overwrite values that API-1 may have set.
            'api_mileage_raw': row.get('distance_travelled') or '',
            'api_engine_hours_raw': row.get('engine_run_time') or '',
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
        Parse cumulative mileage from the API-1 (/report/by-object) response.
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
        Parse an H:MM:SS / HH:MM:SS duration into decimal hours.
        Used for API-1's cumulative engine_hours AND API-2's period
        engine_run_time — both use the same "H:MM:SS" text format.
        Input:  "2:05:46"  or  "405:14:42"
        Output: 2.0961... / 405.245... (decimal hours)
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
    def _parse_unit_value(text):
        """
        Generic numeric parser for API-2's "<number> <unit>" strings.
        Handles: "121 km", "53 l", "2.46 km/lt", "0.00 l", "919 l".
        Output: leading float, or 0.0 if unparseable.
        """
        if not text:
            return 0.0
        match = re.match(r'^\s*(-?\d+(?:\.\d+)?)', str(text))
        if not match:
            _logger.warning('_parse_unit_value: cannot parse "%s"', text)
            return 0.0
        return float(match.group(1))