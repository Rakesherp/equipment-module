# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _


class ResConfigSettingsInherit(models.TransientModel):
    _inherit = 'res.config.settings'

    construction_overrun_warning_percentage = fields.Float(
        string="Overrun Warning Threshold (%)", default=80.0,
        config_parameter='tk_construction_extended.overrun_warning_percentage',
        help="Raise a warning alert when budget line utilization crosses this percentage.")
    construction_overrun_critical_percentage = fields.Float(
        string="Overrun Critical Threshold (%)", default=100.0,
        config_parameter='tk_construction_extended.overrun_critical_percentage',
        help="Raise a critical alert when budget line utilization crosses this percentage.")
    construction_maintenance_high_value_threshold = fields.Float(
        string="Maintenance High-Value Threshold", default=50000.0,
        config_parameter='tk_construction_extended.maintenance_high_value_threshold',
        help="Maintenance work orders above this amount require an additional Regional Manager approval.")


class ProjectBudgetInherit(models.Model):
    _inherit = 'project.budget'

    overrun_alert_ids = fields.One2many('construction.overrun.alert', 'budget_line_id', string="Overrun Alerts")
    overrun_status = fields.Selection([
        ('ok', 'Within Budget'),
        ('warning', 'Approaching Limit'),
        ('critical', 'Overrun')], string="Overrun Status", compute="_compute_overrun_status")

    @api.depends('total_spent')
    def _compute_overrun_status(self):
        icp = self.env['ir.config_parameter'].sudo()
        warning = float(icp.get_param('tk_construction_extended.overrun_warning_percentage', 80.0))
        critical = float(icp.get_param('tk_construction_extended.overrun_critical_percentage', 100.0))
        for rec in self:
            if rec.total_spent >= critical:
                rec.overrun_status = 'critical'
            elif rec.total_spent >= warning:
                rec.overrun_status = 'warning'
            else:
                rec.overrun_status = 'ok'

    def _check_overrun_and_alert(self):
        icp = self.env['ir.config_parameter'].sudo()
        warning = float(icp.get_param('tk_construction_extended.overrun_warning_percentage', 80.0))
        critical = float(icp.get_param('tk_construction_extended.overrun_critical_percentage', 100.0))
        alert_obj = self.env['construction.overrun.alert']
        for rec in self:
            pct = rec.total_spent  # non-stored computed field; always evaluated live here
            level = False
            if pct >= critical:
                level = 'critical'
            elif pct >= warning:
                level = 'warning'
            if not level:
                continue
            existing_open = alert_obj.search([
                ('budget_line_id', '=', rec.id),
                ('state', '=', 'open'),
                ('alert_level', '=', level)], limit=1)
            if existing_open:
                continue
            alert = alert_obj.create({
                'budget_line_id': rec.id,
                'project_id': rec.project_id.id,
                'alert_level': level,
                'threshold_percentage': critical if level == 'critical' else warning,
                'actual_percentage': pct,
            })
            responsible = rec.project_id.manager_ids | rec.project_id.user_id
            if responsible:
                alert.activity_schedule(
                    'mail.mail_activity_data_todo',
                    summary=_("Budget %s: %s") % (level.upper(), rec.display_name),
                    note=_("Budget line %s has reached %.1f%% utilization (threshold %.1f%%).") % (
                        rec.display_name, pct, alert.threshold_percentage),
                    user_id=(rec.project_id.user_id.id or self.env.user.id))

    def check_all_budget_overrun(self):
        """Called by scheduled action to sweep all budget lines daily.
        total_spent is a non-stored compute field (base module design), so this sweep
        is the authoritative overrun check; real-time triggers from job order completion
        (see job_order_inherit.py) provide earlier detection for the common case."""
        all_lines = self.search([])
        all_lines._check_overrun_and_alert()


class ConstructionOverrunAlert(models.Model):
    _name = 'construction.overrun.alert'
    _description = "Construction Budget Overrun Alert"
    _inherit = ['mail.thread']
    _order = 'id desc'

    budget_line_id = fields.Many2one('project.budget', string="Budget Line", required=True, ondelete='cascade')
    project_id = fields.Many2one('tk.construction.project', string="Sub Project")
    date = fields.Datetime(string="Raised On", default=fields.Datetime.now)
    alert_level = fields.Selection([
        ('warning', 'Warning'),
        ('critical', 'Critical')], string="Level", required=True, tracking=True)
    threshold_percentage = fields.Float(string="Threshold (%)")
    actual_percentage = fields.Float(string="Actual Utilization (%)")
    state = fields.Selection([
        ('open', 'Open'),
        ('acknowledged', 'Acknowledged'),
        ('resolved', 'Resolved')], string="Status", default='open', tracking=True)
    acknowledged_by = fields.Many2one('res.users', string="Acknowledged By", readonly=True)
    remarks = fields.Text(string="Remarks")

    def action_acknowledge(self):
        self.write({'state': 'acknowledged', 'acknowledged_by': self.env.user.id})

    def action_resolve(self):
        self.write({'state': 'resolved'})


class JobOrderOverrunHook(models.Model):
    """Trigger a near real-time overrun check whenever a work order is completed,
    since project.budget's spent/utilization fields are computed non-stored in the base module."""
    _inherit = 'job.order'

    def action_complete_work_order(self):
        result = super().action_complete_work_order()
        if self.state == 'complete':
            budget_lines = self.env['project.budget'].search([('project_id', '=', self.project_id.id)])
            budget_lines._check_overrun_and_alert()
        return result
