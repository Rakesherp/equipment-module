from odoo import models, fields

class FleetAPILog(models.Model):
    _name = 'fleet.api.log'
    _description = 'API Log'
    _order = 'id desc'

    name = fields.Char(default="API Call")
    request_url = fields.Char()
    request_payload = fields.Text()
    response = fields.Text()
    status_code = fields.Integer()
    state = fields.Selection([
        ('success', 'Success'),
        ('failed', 'Failed')
    ])
