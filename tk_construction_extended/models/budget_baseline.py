# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SubProjectBudgetInherit(models.Model):
    _inherit = 'sub.project.budget'

    baseline_ids = fields.One2many('construction.budget.baseline', 'sub_project_budget_id', string="Baselines")
    baseline_count = fields.Integer(string="Baseline Count", compute="_compute_baseline_count")
    active_baseline_id = fields.Many2one('construction.budget.baseline', string="Active Baseline",
                                          compute="_compute_active_baseline", store=True)
    baseline_amount = fields.Monetary(string="Baseline Budget Amount", related='active_baseline_id.total_baseline_amount')
    revised_variance_amount = fields.Monetary(string="Variance (Revised - Baseline)",
                                               compute="_compute_variance")
    revised_variance_percentage = fields.Float(string="Variance (%)", compute="_compute_variance")
    revision_log_ids = fields.One2many('construction.budget.revision.log', 'sub_project_budget_id',
                                        string="Revision Log")

    def _compute_baseline_count(self):
        for rec in self:
            rec.baseline_count = len(rec.baseline_ids)

    @api.depends('baseline_ids.state')
    def _compute_active_baseline(self):
        for rec in self:
            locked = rec.baseline_ids.filtered(lambda b: b.state == 'locked')
            rec.active_baseline_id = locked[-1].id if locked else False

    @api.depends('total_budget_amount', 'active_baseline_id.total_baseline_amount')
    def _compute_variance(self):
        for rec in self:
            baseline = rec.active_baseline_id.total_baseline_amount
            rec.revised_variance_amount = rec.total_budget_amount - baseline
            rec.revised_variance_percentage = (rec.revised_variance_amount / baseline * 100.0) if baseline else 0.0

    def action_freeze_baseline(self):
        for rec in self:
            if not rec.budget_line_ids:
                raise UserError(_("Cannot freeze an empty budget."))
            baseline = self.env['construction.budget.baseline'].create({
                'sub_project_budget_id': rec.id,
                'version_no': rec.baseline_count + 1,
            })
            for line in rec.budget_line_ids:
                self.env['construction.budget.baseline.line'].create({
                    'baseline_id': baseline.id,
                    'job_type_id': line.job_type_id.id,
                    'sub_category_id': line.sub_category_id.id,
                    'baseline_qty': line.total_qty,
                    'baseline_rate': line.price_per_qty,
                    'baseline_amount': line.budget,
                })
            baseline.state = 'locked'
            self.env['construction.budget.revision.log'].create({
                'sub_project_budget_id': rec.id,
                'source': 'baseline',
                'change_amount': baseline.total_baseline_amount,
                'reason': _('Baseline version %s frozen') % baseline.version_no,
            })

    def action_view_baselines(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Budget Baselines'),
            'res_model': 'construction.budget.baseline',
            'domain': [('sub_project_budget_id', '=', self.id)],
            'context': {'default_sub_project_budget_id': self.id},
            'view_mode': 'list,form',
            'target': 'current'
        }


class ConstructionBudgetBaseline(models.Model):
    _name = 'construction.budget.baseline'
    _description = "Construction Budget Baseline (Frozen Snapshot)"
    _order = 'version_no desc'

    name = fields.Char(string="Baseline Name", compute='_compute_name', store=True)
    sub_project_budget_id = fields.Many2one('sub.project.budget', string="Sub Project Budget",
                                             required=True, ondelete='cascade')
    project_id = fields.Many2one(related='sub_project_budget_id.sub_project_id', string="Sub Project")
    version_no = fields.Integer(string="Version No.", default=1)
    baseline_date = fields.Date(string="Baseline Date", default=fields.Date.today)
    state = fields.Selection([('draft', 'Draft'), ('locked', 'Locked')], default='draft', string="Status")
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    line_ids = fields.One2many('construction.budget.baseline.line', 'baseline_id', string="Baseline Lines")
    total_baseline_amount = fields.Monetary(string="Total Baseline Amount", compute="_compute_total", store=True)

    @api.depends('sub_project_budget_id', 'version_no')
    def _compute_name(self):
        for rec in self:
            rec.name = "%s - v%s" % (rec.sub_project_budget_id.name or '', rec.version_no)

    @api.depends('line_ids.baseline_amount')
    def _compute_total(self):
        for rec in self:
            rec.total_baseline_amount = sum(rec.line_ids.mapped('baseline_amount'))


class ConstructionBudgetBaselineLine(models.Model):
    _name = 'construction.budget.baseline.line'
    _description = "Budget Baseline Line"
    _rec_name = 'job_type_id'

    baseline_id = fields.Many2one('construction.budget.baseline', string="Baseline", ondelete='cascade')
    currency_id = fields.Many2one(related='baseline_id.currency_id', string="Currency")
    job_type_id = fields.Many2one('job.type', string="Work Type")
    sub_category_id = fields.Many2one('job.sub.category', string="Work Sub Type")
    baseline_qty = fields.Float(string="Baseline Qty.")
    baseline_rate = fields.Monetary(string="Baseline Rate")
    baseline_amount = fields.Monetary(string="Baseline Amount")

    current_amount = fields.Monetary(string="Current Revised Amount", compute="_compute_current")
    variance_amount = fields.Monetary(string="Variance", compute="_compute_current")
    variance_percentage = fields.Float(string="Variance (%)", compute="_compute_current")

    def _compute_current(self):
        for rec in self:
            current_line = self.env['project.budget'].search([
                ('sub_project_budget_id', '=', rec.baseline_id.sub_project_budget_id.id),
                ('job_type_id', '=', rec.job_type_id.id),
                ('sub_category_id', '=', rec.sub_category_id.id),
            ], limit=1)
            rec.current_amount = current_line.budget if current_line else 0.0
            rec.variance_amount = rec.current_amount - rec.baseline_amount
            rec.variance_percentage = (rec.variance_amount / rec.baseline_amount * 100.0) if rec.baseline_amount else 0.0


class ConstructionBudgetRevisionLog(models.Model):
    _name = 'construction.budget.revision.log'
    _description = "Budget Revision Log"
    _order = 'id desc'

    sub_project_budget_id = fields.Many2one('sub.project.budget', string="Sub Project Budget",
                                             required=True, ondelete='cascade')
    date = fields.Datetime(string="Date", default=fields.Datetime.now)
    changed_by = fields.Many2one('res.users', string="Changed By", default=lambda self: self.env.user)
    source = fields.Selection([
        ('manual', 'Manual Revision'),
        ('vo', 'Variation Order'),
        ('baseline', 'Baseline Freeze')], string="Source", default='manual')
    variation_order_id = fields.Many2one('construction.variation.order', string="Variation Order")
    change_amount = fields.Monetary(string="Change Amount")
    currency_id = fields.Many2one('res.currency', related='sub_project_budget_id.currency_id')
    reason = fields.Char(string="Reason / Note")
