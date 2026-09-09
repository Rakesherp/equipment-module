# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ConstructionSafetyIncident(models.Model):
    _name = 'construction.safety.incident'
    _description = "Safety Incident / Near Miss"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Incident No.", required=True, readonly=True, copy=False, default=lambda self: _('New'))
    incident_type = fields.Selection([
        ('near_miss', 'Near Miss'),
        ('minor_injury', 'Minor Injury (First Aid)'),
        ('major_injury', 'Major Injury (Lost Time)'),
        ('fatality', 'Fatality'),
        ('property_damage', 'Property / Equipment Damage'),
        ('fire', 'Fire'),
        ('environmental', 'Environmental')], string="Incident Type", required=True, tracking=True)
    severity = fields.Selection([
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical')], string="Severity", default='low', required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('reported', 'Reported'),
        ('investigation', 'Under Investigation'),
        ('corrective_action', 'Corrective Action'),
        ('closed', 'Closed')], string="Status", default='draft', tracking=True)

    site_id = fields.Many2one('tk.construction.site', string="Project")
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", tracking=True)
    job_order_id = fields.Many2one('job.order', string="Work Order")
    equipment_id = fields.Many2one('construction.equipment', string="Equipment Involved")

    date = fields.Datetime(string="Date & Time", default=fields.Datetime.now, required=True, tracking=True)
    location = fields.Char(string="Exact Location")
    reported_by = fields.Many2one('res.users', string="Reported By", default=lambda self: self.env.user,
                                   tracking=True)
    involved_employee_ids = fields.Many2many('hr.employee', string="Persons Involved")
    involved_partner_ids = fields.Many2many('res.partner', string="External Persons Involved")

    description = fields.Text(string="Incident Description")
    immediate_action_taken = fields.Text(string="Immediate Action Taken")

    investigator_id = fields.Many2one('res.users', string="Investigated By")
    root_cause = fields.Text(string="Root Cause")
    corrective_action = fields.Text(string="Corrective Action")
    preventive_action = fields.Text(string="Preventive Action")
    target_close_date = fields.Date(string="Target Close Date")

    lost_time_days = fields.Integer(string="Lost Time (Days)",
                                     help="Used for LTIFR (Lost Time Injury Frequency Rate) reporting.")
    closed_by = fields.Many2one('res.users', string="Closed By", readonly=True)
    closed_date = fields.Date(string="Closed Date", readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.safety.incident') or _('New')
        return super().create(vals_list)

    @api.onchange('project_id')
    def _onchange_project_id(self):
        for rec in self:
            rec.site_id = rec.project_id.construction_site_id.id

    def action_report(self):
        self.write({'state': 'reported'})

    def action_start_investigation(self):
        for rec in self:
            if not rec.investigator_id:
                rec.investigator_id = self.env.user.id
            rec.state = 'investigation'

    def action_move_corrective_action(self):
        for rec in self:
            if not rec.root_cause:
                raise UserError(_("Please record the root cause before moving to corrective action."))
            rec.state = 'corrective_action'

    def action_close(self):
        for rec in self:
            if not rec.corrective_action:
                raise UserError(_("Please record the corrective action taken before closing."))
            rec.write({
                'state': 'closed',
                'closed_by': self.env.user.id,
                'closed_date': fields.Date.today(),
            })

    def action_reset_draft(self):
        self.write({'state': 'draft'})
