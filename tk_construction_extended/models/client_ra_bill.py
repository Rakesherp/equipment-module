# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ConstructionClientRaBill(models.Model):
    _name = 'construction.client.ra.bill'
    _description = "Client RA Bill (Progress Invoicing)"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="RA Bill No.", required=True, readonly=True, copy=False, default=lambda self: _('New'))
    ra_number = fields.Integer(string="RA Sequence No.", help="1st, 2nd, 3rd... running account bill for the project.")
    state = fields.Selection([
        ('draft', 'Draft'),
        ('measurement', 'Measurement Entry'),
        ('certified', 'Certified by Engineer'),
        ('approved', 'Approved'),
        ('invoiced', 'Invoiced'),
        ('cancel', 'Cancelled')], string="Status", default='draft', tracking=True)

    site_id = fields.Many2one('tk.construction.site', string="Project")
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", required=True, tracking=True)
    client_id = fields.Many2one('res.partner', string="Client", required=True)
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    period_from = fields.Date(string="Period From")
    period_to = fields.Date(string="Period To", default=fields.Date.today)
    certified_by = fields.Many2one('res.users', string="Certified By (Site Engineer)", readonly=True, tracking=True)
    certified_date = fields.Date(string="Certified Date", readonly=True)
    approved_by = fields.Many2one('res.users', string="Approved By", readonly=True, tracking=True)

    retention_percentage = fields.Float(string="Retention (%)", default=5.0)
    tax_id = fields.Many2one('account.tax', string="Tax", domain="[('type_tax_use', '=', 'sale')]")

    ra_bill_line_ids = fields.One2many('construction.client.ra.bill.line', 'ra_bill_id', string="Measurement Lines")

    gross_amount = fields.Monetary(string="Gross Bill Amount (Cumulative)", compute="_compute_amounts", store=True)
    this_bill_amount = fields.Monetary(string="This Bill Amount", compute="_compute_amounts", store=True)
    retention_amount = fields.Monetary(string="Retention Amount", compute="_compute_amounts", store=True)
    tax_amount = fields.Monetary(string="Tax Amount", compute="_compute_amounts", store=True)
    net_payable = fields.Monetary(string="Net Payable", compute="_compute_amounts", store=True)

    invoice_id = fields.Many2one('account.move', string="Client Invoice", readonly=True, copy=False)
    invoice_status = fields.Selection(related='invoice_id.payment_state', string="Payment Status")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.client.ra.bill') or _('New')
        return super().create(vals_list)

    @api.onchange('project_id')
    def _onchange_project_id(self):
        for rec in self:
            rec.site_id = rec.project_id.construction_site_id.id
            rec.ra_number = self.search_count([('project_id', '=', rec.project_id.id)]) + 1

    def action_load_boq_lines(self):
        """Pull current budget lines and previously certified cumulative qty to build the measurement sheet."""
        self.ra_bill_line_ids.unlink()
        for rec in self:
            if not rec.project_id.budget_id:
                raise UserError(_("Sub project has no budget defined."))
            previous_bills = self.search([
                ('project_id', '=', rec.project_id.id),
                ('state', 'in', ('approved', 'invoiced')),
                ('id', '!=', rec.id)])
            for budget_line in rec.project_id.budget_id.budget_line_ids:
                previous_qty = sum(previous_bills.mapped('ra_bill_line_ids').filtered(
                    lambda l: l.budget_line_id == budget_line).mapped('this_bill_qty'))
                self.env['construction.client.ra.bill.line'].create({
                    'ra_bill_id': rec.id,
                    'budget_line_id': budget_line.id,
                    'boq_qty': budget_line.total_qty,
                    'rate': budget_line.price_per_qty,
                    'previous_qty_certified': previous_qty,
                })
            rec.state = 'measurement'

    @api.depends('ra_bill_line_ids.this_bill_amount', 'retention_percentage', 'tax_id')
    def _compute_amounts(self):
        for rec in self:
            this_bill = sum(rec.ra_bill_line_ids.mapped('this_bill_amount'))
            rec.this_bill_amount = this_bill
            rec.gross_amount = sum(rec.ra_bill_line_ids.mapped('cumulative_amount'))
            rec.retention_amount = this_bill * (rec.retention_percentage / 100.0)
            base_after_retention = this_bill - rec.retention_amount
            rec.tax_amount = rec.tax_id.compute_all(base_after_retention)['taxes'][0]['amount'] if rec.tax_id else 0.0
            rec.net_payable = base_after_retention + rec.tax_amount

    def action_certify(self):
        for rec in self:
            for line in rec.ra_bill_line_ids:
                if line.this_bill_qty < 0:
                    raise UserError(_("Certified quantity cannot be negative on line: %s") % line.budget_line_id.display_name)
                if line.cumulative_qty > line.boq_qty and not line.allow_over_measurement:
                    raise UserError(_(
                        "Cumulative certified quantity for %s exceeds BOQ quantity. "
                        "Raise a Variation Order or tick 'Allow Over Measurement'."
                    ) % line.budget_line_id.display_name)
            rec.write({
                'state': 'certified',
                'certified_by': self.env.user.id,
                'certified_date': fields.Date.today(),
            })

    def action_approve(self):
        self.write({'state': 'approved', 'approved_by': self.env.user.id})

    def action_create_client_invoice(self):
        for rec in self:
            if rec.invoice_id:
                raise UserError(_("Invoice already created for this RA bill."))
            lines = []
            for line in rec.ra_bill_line_ids.filtered(lambda l: l.this_bill_qty):
                lines.append((0, 0, {
                    'name': "%s (%s)" % (line.budget_line_id.job_type_id.name, line.budget_line_id.sub_category_id.name),
                    'quantity': line.this_bill_qty,
                    'price_unit': line.rate,
                    'tax_ids': [(6, 0, rec.tax_id.ids)] if rec.tax_id else False,
                }))
            if rec.retention_amount:
                lines.append((0, 0, {
                    'name': _("Retention Held (%s%%)") % rec.retention_percentage,
                    'quantity': 1,
                    'price_unit': -rec.retention_amount,
                    'tax_ids': False,
                }))
            invoice = self.env['account.move'].create({
                'partner_id': rec.client_id.id,
                'move_type': 'out_invoice',
                'invoice_date': fields.Date.today(),
                'invoice_origin': rec.name,
                'invoice_line_ids': lines,
            })
            rec.invoice_id = invoice.id
            rec.state = 'invoiced'

    def action_cancel(self):
        self.write({'state': 'cancel'})

    def action_view_invoice(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Client Invoice'),
            'res_model': 'account.move',
            'res_id': self.invoice_id.id,
            'view_mode': 'form',
            'target': 'current'
        }


class ConstructionClientRaBillLine(models.Model):
    _name = 'construction.client.ra.bill.line'
    _description = "Client RA Bill Measurement Line"

    ra_bill_id = fields.Many2one('construction.client.ra.bill', string="RA Bill", ondelete='cascade')
    company_id = fields.Many2one(related='ra_bill_id.company_id', string="Company")
    currency_id = fields.Many2one(related='ra_bill_id.currency_id', string="Currency")
    budget_line_id = fields.Many2one('project.budget', string="BOQ / Budget Line", required=True)
    boq_qty = fields.Float(string="BOQ Qty.")
    rate = fields.Monetary(string="Rate / Unit")
    previous_qty_certified = fields.Float(string="Previous Certified Qty.", readonly=True)
    this_bill_qty = fields.Float(string="This Bill Qty.")
    cumulative_qty = fields.Float(string="Cumulative Qty.", compute="_compute_qty", store=True)
    percentage_complete = fields.Float(string="% Complete", compute="_compute_qty", store=True)
    allow_over_measurement = fields.Boolean(string="Allow Over Measurement (VO Pending)")
    this_bill_amount = fields.Monetary(string="This Bill Amount", compute="_compute_qty", store=True)
    cumulative_amount = fields.Monetary(string="Cumulative Amount", compute="_compute_qty", store=True)

    @api.depends('previous_qty_certified', 'this_bill_qty', 'boq_qty', 'rate')
    def _compute_qty(self):
        for rec in self:
            rec.cumulative_qty = rec.previous_qty_certified + rec.this_bill_qty
            rec.percentage_complete = (rec.cumulative_qty / rec.boq_qty * 100.0) if rec.boq_qty else 0.0
            rec.this_bill_amount = rec.this_bill_qty * rec.rate
            rec.cumulative_amount = rec.cumulative_qty * rec.rate
