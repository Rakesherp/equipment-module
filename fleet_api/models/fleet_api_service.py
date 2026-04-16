import requests
import json
from odoo import models, api, fields
import logging
from datetime import datetime, time
import pytz

_logger = logging.getLogger(__name__)

class FlletAPIService(models.Model):
    _name = 'fleet.api.service'
    _description = 'Fleet API Service'
    _order = 'id desc'

    name = fields.Char()
    last_sync_datetime = fields.Datetime(string="Last Synced")
    next_sync_datetime = fields.Datetime(string="Next Sync")
    record_count = fields.Integer()
    status = fields.Selection([('failed','Failed'),('success','Success')])


    @api.model
    def fetch_unit_report(self):
        url = self.env['ir.config_parameter'].sudo().get_param('fleet.api_url')
        #url = "https://erp.castlematic.com/api/unit/report"

        api_key = self.env['ir.config_parameter'].sudo().get_param('fleet.api_key')
        #api_key = "castlematic_4be2f065f174da60b38058272c70a802e1c33b478sh"

        headers = {
            "accept": "application/json",
            "Content-Type": "application/json",
            "x-api-key": api_key
        }

        user_tz = self.env.user.tz or 'UTC'
        tz = pytz.timezone(user_tz)

        today = datetime.now(tz).date()

        from_dt = tz.localize(datetime.combine(today, time(1, 0, 0)))
        to_dt = tz.localize(datetime.combine(today, time(23, 0, 0)))

        from_time = int(from_dt.timestamp())
        to_time = int(to_dt.timestamp())
        _logger.info('Request Call Initiated')
        payload = {
            "from_time": from_time,
            "to_time": to_time
        }

        status = 'failed'
        response_text = ''
        status_code = 0
        record_count = 0

        try:
            response = requests.post(url, headers=headers, json=payload, timeout=30)
            status_code = response.status_code
            data = response.json().get('data',[])
            _logger.info('Response Data : %s',data)
            response_text = response.text

            if status_code == 200:
                status = 'success'
                # You will process response later
                self.process_fleet_data(data)
            else:
                status = 'failed'

        except Exception as e:
            response_text = str(e)
            _logger.info('Failed Reason : %s',e)
            status = 'failed'

        _logger.info('Resonse text : %s',response_text)
        # Log entry
        self.env['fleet.api.log'].create({
            'request_url': url,
            'request_payload': json.dumps(payload),
            'response': response_text,
            'status_code': status_code,
            'state': status
        })
        self.create([{'name':'API Call Details','status':status, 'record_count':record_count,
            'last_sync_datetime': datetime.now(), 'next_sync_datetime':datetime.now()}])

        return True

    def process_fleet_data(self, data=[]):

        def clean_float(value):
            if value:
                return float(value.split()[0])
            return 0.0

        def time_to_float(val):
            h, m, s = map(int, val.split(':'))
            return h + (m/60) + (s/3600)

        fleet_obj = self.env['fleet.vehicle']
        fuel_obj = self.env['fleet.fuel.log']
        for row in data:
            vehicle_no = row.get('grouping')
            vehicle = fleet_obj.search([('grouping_sensor', '=', vehicle_no)], limit=1)
            if vehicle:
                fuel_vals = {
                    "vehicle_id": vehicle.id,
                    "distance_travelled": clean_float(row.get("distance_travelled","")),
                    "engine_run_time": time_to_float(row.get("engine_run_time","0:00:00")),
                    "initial_fuel": clean_float(row.get("initial_fuel_level","")),
                    "filled": clean_float(row.get("filled","")),
                    "fuel_consumed": clean_float(row.get("fuel_consumed","")),
                    "final_fuel_level": clean_float(row.get("final_fuel_level","")),
                    "mileage": clean_float(row.get("mileage","")),
                    "total_fillings": clean_float(row.get("total_fillings","")),
                    "total_thefts": clean_float(row.get("total_thefts","")),
                    "stolen_fuel": clean_float(row.get("stolen","")),
                    "quantity": 1,
                    "total_cost": 0,
                    "odometer": 0,
                    'currency_id': self.env.company.currency_id.id,
                    }
                fuel_id = fuel_obj.create([fuel_vals])

            else:
                # Vehicle not found log
                self.env['fleet.api.log'].create({
                    'request_url': 'Fleet Sync',
                    'request_payload': vehicle_no,
                    'response': 'Vehicle Not Found in Odoo',
                    'status_code': 404,
                    'state': 'failed'
                })
            