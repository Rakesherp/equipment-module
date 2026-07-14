# -*- coding: utf-8 -*-

from odoo import models, fields


class FleetAPILog(models.Model):
    _name = 'fleet.api.log'
    _description = 'Fleet API Log'
    _order = 'id desc'

    name = fields.Char(default='API Call')
    api_type = fields.Selection([
        ('api1_odometer', 'API-1: Live Odometers'),
        ('api2_logsheet', 'API-2: Daily Log Sheet'),
        ('discovery',     'Object ID Discovery'),
        ('general',       'General'),
    ], string='API Type', default='general')
    request_url = fields.Char(string='Request URL')
    request_payload = fields.Text(string='Request Payload')
    response = fields.Text(string='Response')
    status_code = fields.Integer(string='Status Code')
    state = fields.Selection([
        ('success', 'Success'),
        ('failed', 'Failed'),
    ], string='Status')
    # NEW: timestamp for filtering/searching logs by date
    create_date = fields.Datetime(string='Created On', readonly=True)