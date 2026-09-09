# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from dateutil.relativedelta import relativedelta
from odoo import api, fields, models, _


class ConstructionPmTaskTemplate(models.Model):
    _name = 'construction.pm.task.template'
    _description = "Preventive Maintenance Task Template (per Equipment Category)"

    category_id = fields.Many2one('construction.equipment.category', string="Equipment Category", required=True)
    name = fields.Char(string="Task", required=True, help="e.g. Engine Oil Change, Hydraulic Oil Change")
    interval_type = fields.Selection([('time', 'Time Based'), ('usage', 'Usage Based')],
                                      string="Interval Type", default='usage', required=True)
    time_interval_days = fields.Integer(string="Every (Days)")
    usage_interval = fields.Float(string="Every (Hours/KM)")


class ConstructionPmSchedule(models.Model):
    _name = 'construction.pm.schedule'
    _description = "Equipment Preventive Maintenance Schedule"

    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, ondelete='cascade')
    active = fields.Boolean(default=True)
    task_ids = fields.One2many('construction.pm.schedule.task', 'schedule_id', string="PM Tasks")
    task_count = fields.Integer(compute='_compute_task_count')
    due_task_count = fields.Integer(compute='_compute_task_count')

    def _compute_task_count(self):
        for rec in self:
            rec.task_count = len(rec.task_ids)
            rec.due_task_count = len(rec.task_ids.filtered(lambda t: t.state == 'due'))

    def action_generate_from_category_template(self):
        for rec in self:
            existing_names = rec.task_ids.mapped('name')
            for template in rec.equipment_id.category_id.pm_task_template_ids:
                if template.name in existing_names:
                    continue
                self.env['construction.pm.schedule.task'].create({
                    'schedule_id': rec.id,
                    'name': template.name,
                    'interval_type': template.interval_type,
                    'time_interval_days': template.time_interval_days,
                    'usage_interval': template.usage_interval,
                    'last_done_date': fields.Date.today(),
                    'last_done_reading': rec.equipment_id.current_reading,
                })


class ConstructionPmScheduleTask(models.Model):
    _name = 'construction.pm.schedule.task'
    _description = "Preventive Maintenance Task Line"
    _order = 'next_due_date'

    schedule_id = fields.Many2one('construction.pm.schedule', string="Schedule", required=True, ondelete='cascade')
    equipment_id = fields.Many2one(related='schedule_id.equipment_id', store=True, string="Equipment")
    name = fields.Char(string="Task", required=True)
    interval_type = fields.Selection([('time', 'Time Based'), ('usage', 'Usage Based')],
                                      string="Interval Type", default='usage', required=True)
    time_interval_days = fields.Integer(string="Every (Days)")
    usage_interval = fields.Float(string="Every (Hours/KM)")

    last_done_date = fields.Date(string="Last Done Date")
    last_done_reading = fields.Float(string="Last Done Reading")
    next_due_date = fields.Date(string="Next Due Date", compute='_compute_next_due', store=True)
    next_due_reading = fields.Float(string="Next Due Reading", compute='_compute_next_due', store=True)
    remaining_usage = fields.Float(string="Remaining Usage", compute='_compute_remaining')
    remaining_days = fields.Integer(string="Remaining Days", compute='_compute_remaining')

    state = fields.Selection([('ok', 'OK'), ('due', 'Due'), ('requested', 'Request Raised')],
                              string="Status", default='ok')
    is_due_now = fields.Boolean(string="Due Now", compute='_compute_is_due_now')

    def _compute_is_due_now(self):
        for rec in self:
            rec.is_due_now = rec.state == 'ok' and rec._is_due()

    @api.depends('last_done_date', 'time_interval_days', 'last_done_reading', 'usage_interval')
    def _compute_next_due(self):
        for rec in self:
            rec.next_due_date = (rec.last_done_date + relativedelta(days=rec.time_interval_days)) \
                if (rec.last_done_date and rec.interval_type == 'time') else False
            rec.next_due_reading = (rec.last_done_reading + rec.usage_interval) \
                if rec.interval_type == 'usage' else False

    def _compute_remaining(self):
        today = fields.Date.today()
        for rec in self:
            rec.remaining_days = (rec.next_due_date - today).days if rec.next_due_date else 0
            rec.remaining_usage = (rec.next_due_reading - rec.equipment_id.current_reading) \
                if rec.next_due_reading else 0.0

    def _is_due(self):
        self.ensure_one()
        today = fields.Date.today()
        if self.interval_type == 'time' and self.next_due_date and self.next_due_date <= today:
            return True
        if self.interval_type == 'usage' and self.next_due_reading and \
                self.equipment_id.current_reading >= self.next_due_reading:
            return True
        return False

    @api.model
    def cron_generate_pm_requests(self):
        """Scheduled action: scan all active PM tasks and auto-raise maintenance requests when due."""
        tasks = self.search([('state', '=', 'ok')])
        for task in tasks:
            if task._is_due():
                request = self.env['construction.maintenance.request'].create({
                    'equipment_id': task.equipment_id.id,
                    'project_id': task.equipment_id.project_id.id,
                    'request_type': 'preventive',
                    'source': 'pm_due',
                    'pm_schedule_id': task.schedule_id.id,
                    'pm_task_id': task.id,
                    'issue_description': _("Preventive maintenance due: %s") % task.name,
                    'priority': 'medium',
                })
                task.state = 'requested'
                request.activity_schedule(
                    'mail.mail_activity_data_todo',
                    summary=_("Preventive Maintenance Due: %s") % task.equipment_id.display_name,
                    note=_("Task '%s' is due for equipment %s.") % (task.name, task.equipment_id.display_name),
                    user_id=(task.equipment_id.responsible_id.user_id.id or self.env.user.id))
