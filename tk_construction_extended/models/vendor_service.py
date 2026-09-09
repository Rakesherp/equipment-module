# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _


class ConstructionMaintenanceVendorService(models.Model):
    _name = 'construction.maintenance.vendor.service'
    _description = "External Vendor Maintenance Service"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _('New'))
    workorder_id = fields.Many2one('construction.maintenance.workorder', string="Work Order", ondelete='cascade')
    equipment_id = fields.Many2one('construction.equipment', string="Equipment",
                                    related='workorder_id.equipment_id', store=True)
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    vendor_id = fields.Many2one('res.partner', string="Vendor", required=True, tracking=True)
    service_date = fields.Date(string="Service Date", default=fields.Date.today)
    technician_name = fields.Char(string="Vendor Technician")
    service_description = fields.Text(string="Service Requested")
    service_report = fields.Text(string="Service Report")
    attachment_ids = fields.Many2many('ir.attachment', string="Attachments")

    cost = fields.Monetary(string="Service Cost")
    purchase_order_id = fields.Many2one('purchase.order', string="Service PO", readonly=True, copy=False)
    invoice_id = fields.Many2one('account.move', string="Vendor Bill", readonly=True, copy=False)

    warranty_provided = fields.Boolean(string="Warranty Provided on Repair")
    warranty_period_months = fields.Integer(string="Warranty Period (Months)")
    next_service_date = fields.Date(string="Next Service Due")

    state = fields.Selection([
        ('requested', 'Requested'),
        ('po_created', 'PO Created'),
        ('in_service', 'In Service'),
        ('completed', 'Completed'),
        ('invoiced', 'Invoiced')], string="Status", default='requested', tracking=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.maintenance.vendor.service') or _('New')
        return super().create(vals_list)

    def action_create_service_po(self):
        for rec in self:
            po = self.env['purchase.order'].create({
                'partner_id': rec.vendor_id.id,
                'maintenance_service_id': rec.id,
                'order_line': [(0, 0, {
                    'name': rec.service_description or (_("Maintenance Service - %s") % rec.equipment_id.display_name),
                    'product_qty': 1,
                    'price_unit': rec.cost,
                    'date_planned': fields.Datetime.now(),
                })],
            })
            rec.purchase_order_id = po.id
            rec.state = 'po_created'

    def action_start_service(self):
        self.write({'state': 'in_service'})

    def action_complete_service(self):
        self.write({'state': 'completed'})

    def action_create_vendor_bill(self):
        for rec in self:
            invoice = self.env['account.move'].create({
                'partner_id': rec.vendor_id.id,
                'move_type': 'in_invoice',
                'invoice_date': fields.Date.today(),
                'maintenance_service_id': rec.id,
                'invoice_line_ids': [(0, 0, {
                    'name': rec.service_description or (_("Maintenance Service - %s") % rec.equipment_id.display_name),
                    'quantity': 1,
                    'price_unit': rec.cost,
                })],
            })
            rec.invoice_id = invoice.id
            rec.state = 'invoiced'
