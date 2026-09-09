# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ConstructionVariationOrder(models.Model):
    _name = 'construction.variation.order'
    _description = "Construction Variation / Change Order"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="VO No.", required=True, readonly=True, copy=False, default=lambda self: _('New'))
    vo_type = fields.Selection([
        ('addition', 'Addition of Work'),
        ('omission', 'Omission of Work'),
        ('substitution', 'Substitution'),
        ('design_change', 'Design Change'),
        ('rate_revision', 'Rate Revision')], string="VO Type", required=True, default='addition', tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('client_review', 'Client Review'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('implemented', 'Implemented'),
        ('cancel', 'Cancelled')], string="Status", default='draft', tracking=True)

    # Project Details
    site_id = fields.Many2one('tk.construction.site', string="Project")
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", required=True, tracking=True)
    job_sheet_id = fields.Many2one('job.costing', string="Project Phase(WBS)",
                                    domain="[('project_id', '=', project_id)]")
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    # Client Reference
    client_id = fields.Many2one('res.partner', string="Client")
    client_reference = fields.Char(string="Client Approval Ref.", tracking=True)
    date = fields.Date(string="Date Raised", default=fields.Date.today, tracking=True)
    requested_by = fields.Many2one('res.users', string="Requested By",
                                    default=lambda self: self.env.user, tracking=True)
    approved_by = fields.Many2one('res.users', string="Approved By", tracking=True, readonly=True)
    approval_date = fields.Date(string="Approval Date", tracking=True, readonly=True)

    reason = fields.Text(string="Reason for Variation")
    description = fields.Text(string="Scope Description")
    reject_reason = fields.Text(string="Rejection Reason")
    schedule_impact_days = fields.Integer(string="Schedule Impact (Days)",
                                           help="Additional / reduced days this VO adds to the project schedule.")

    vo_line_ids = fields.One2many('construction.variation.order.line', 'vo_id', string="VO Lines")

    cost_impact_total = fields.Monetary(string="Internal Cost Impact", compute="_compute_totals", store=True)
    price_impact_total = fields.Monetary(string="Client Billing Impact", compute="_compute_totals", store=True)
    margin_impact_total = fields.Monetary(string="Margin Impact", compute="_compute_totals", store=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.variation.order') or _('New')
        return super().create(vals_list)

    @api.depends('vo_line_ids.cost_amount', 'vo_line_ids.price_amount')
    def _compute_totals(self):
        for rec in self:
            rec.cost_impact_total = sum(rec.vo_line_ids.mapped('cost_amount'))
            rec.price_impact_total = sum(rec.vo_line_ids.mapped('price_amount'))
            rec.margin_impact_total = rec.price_impact_total - rec.cost_impact_total

    @api.onchange('project_id')
    def _onchange_project_id(self):
        for rec in self:
            rec.site_id = rec.project_id.construction_site_id.id
            rec.client_id = False

    def action_submit(self):
        for rec in self:
            if not rec.vo_line_ids:
                raise UserError(_("Please add at least one VO line before submitting."))
            rec.state = 'submitted'

    def action_send_client_review(self):
        self.write({'state': 'client_review'})

    def action_approve(self):
        for rec in self:
            rec.write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approval_date': fields.Date.today(),
            })

    def action_reject(self):
        for rec in self:
            if not rec.reject_reason:
                raise UserError(_("Please specify a rejection reason."))
            rec.state = 'rejected'

    def action_implement(self):
        """Push VO quantities into the project budget (additional_qty) so cost/RA billing reflects the change."""
        for rec in self:
            if rec.state != 'approved':
                raise UserError(_("Only approved VOs can be implemented."))
            for line in rec.vo_line_ids:
                sign = -1 if rec.vo_type == 'omission' else 1
                if line.budget_line_id:
                    line.budget_line_id.additional_qty += sign * line.qty
                else:
                    budget_line = self.env['project.budget'].search([
                        ('sub_project_budget_id', '=', rec.project_id.budget_id.id),
                        ('job_type_id', '=', line.work_type_id.id),
                        ('sub_category_id', '=', line.sub_category_id.id),
                    ], limit=1)
                    if budget_line:
                        budget_line.additional_qty += sign * line.qty
                        line.budget_line_id = budget_line.id
            log_vals = {
                'sub_project_budget_id': rec.project_id.budget_id.id,
                'source': 'vo',
                'variation_order_id': rec.id,
                'change_amount': rec.cost_impact_total if rec.vo_type != 'omission' else -rec.cost_impact_total,
                'reason': rec.reason or rec.name,
            }
            self.env['construction.budget.revision.log'].create(log_vals)
            rec.state = 'implemented'

    def action_cancel(self):
        self.write({'state': 'cancel'})

    def action_reset_draft(self):
        self.write({'state': 'draft'})


class ConstructionVariationOrderLine(models.Model):
    _name = 'construction.variation.order.line'
    _description = "Variation Order Line"

    vo_id = fields.Many2one('construction.variation.order', string="VO", ondelete='cascade')
    company_id = fields.Many2one(related='vo_id.company_id', string="Company")
    currency_id = fields.Many2one(related='vo_id.currency_id', string="Currency")
    work_type_id = fields.Many2one('job.type', string="Work Type", required=True)
    sub_activity_ids = fields.Many2many(related="work_type_id.sub_category_ids", string="Sub Activities")
    sub_category_id = fields.Many2one('job.sub.category', string="Work Sub Type",
                                       domain="[('id', 'in', sub_activity_ids)]")
    description = fields.Char(string="Description")
    qty = fields.Float(string="Qty.", default=1.0)
    uom_id = fields.Many2one('uom.uom', string="UOM")
    cost_rate = fields.Monetary(string="Internal Cost / Unit")
    cost_amount = fields.Monetary(string="Internal Cost Amount", compute="_compute_amounts", store=True)
    price_rate = fields.Monetary(string="Client Rate / Unit")
    price_amount = fields.Monetary(string="Client Billing Amount", compute="_compute_amounts", store=True)
    budget_line_id = fields.Many2one('project.budget', string="Linked Budget Line")

    @api.depends('qty', 'cost_rate', 'price_rate')
    def _compute_amounts(self):
        for rec in self:
            rec.cost_amount = rec.qty * rec.cost_rate
            rec.price_amount = rec.qty * rec.price_rate
