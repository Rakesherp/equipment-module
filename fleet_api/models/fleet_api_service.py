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
        url = "https://erp.castlematic.com/api/unit/report"

        api_key = self.env['ir.config_parameter'].sudo().get_param('fleet.api_key')
        api_key = "castlematic_4be2f065f174da60b38058272c70a802e1c33b478sh"

        headers = {
            "accept": "application/json",
            "Content-Type": "application/json",
            "x-api-key": api_key
        }

        user_tz = self.env.user.tz or 'UTC'
        tz = pytz.timezone(user_tz)

        today = datetime.now(tz).date()

        from_dt = tz.localize(datetime.combine(today, time(11, 0, 0)))
        to_dt = tz.localize(datetime.combine(today, time(12, 0, 0)))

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
            response = requests.get(url, headers=headers, json=payload, timeout=30)
            status_code = response.status_code
            data = response.json()
            _logger.info('Response Data : %s',data)
            response_text = response.text

            if status_code == 200:
                status = 'success'
                # You will process response later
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
