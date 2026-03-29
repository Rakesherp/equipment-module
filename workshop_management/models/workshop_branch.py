from odoo import models, fields

class WorkshopBranch(models.Model):
    _name = "workshop.branch"
    _description = "Workshop Branch"

    name = fields.Char(required=True)
    code = fields.Char()
    location = fields.Char()
    manager_id = fields.Many2one("res.users")
    warehouse_id = fields.Many2one("stock.warehouse")