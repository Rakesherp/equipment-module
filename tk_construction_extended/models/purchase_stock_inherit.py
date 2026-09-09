# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import fields, models


class PurchaseOrderInherit(models.Model):
    _inherit = 'purchase.order'

    maintenance_service_id = fields.Many2one('construction.maintenance.vendor.service', string="Maintenance Service")
    maintenance_spare_line_id = fields.Many2one('construction.maintenance.spare.line', string="Maintenance Spare Line")


class AccountMoveInherit(models.Model):
    _inherit = 'account.move'

    maintenance_service_id = fields.Many2one('construction.maintenance.vendor.service', string="Maintenance Service")


class StockPickingInherit(models.Model):
    _inherit = 'stock.picking'

    maintenance_workorder_id = fields.Many2one('construction.maintenance.workorder', string="Maintenance Work Order")
