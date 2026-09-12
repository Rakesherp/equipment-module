# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models, _


class WorkshopDashboard(models.Model):
    _inherit = 'workshop.job.sheet'

    @api.model
    def get_workshop_dashboard_data(self, workshop_id=False):
        """Return live KPI data for the Workshop Dashboard."""
        today = fields.Date.context_today(self)
        week_end = today + timedelta(days=7)

        job_domain = []
        if workshop_id:
            job_domain.append(('workshop_id', '=', int(workshop_id)))

        def count(model, domain):
            return self.env[model].search_count(domain)

        open_job_domain = job_domain + [('state', '!=', 'done')]
        diagnosis_domain = job_domain + [('state', '=', 'diagnosis')]
        approval_domain = job_domain + [('state', '=', 'approved')]
        done_today_domain = job_domain + [('state', '=', 'done'), ('date', '=', today)]

        wo_domain = []
        demand_domain = []
        allocation_domain = []
        if workshop_id:
            workshop_id = int(workshop_id)
            wo_domain.append(('workshop_id', '=', workshop_id))
            demand_domain.append(('workshop_id', '=', workshop_id))
            allocation_domain.append(('workshop_id', '=', workshop_id))

        # fleet_operations_pro uses fleet.maintenance.schedule.
        # is_overdue is a non-stored computed field, so it cannot be
        # searched directly. Evaluate it on active schedules so both
        # time-based and meter-based PM schedules are included.
        Schedule = self.env['fleet.maintenance.schedule']
        active_schedules = Schedule.search([('active', '=', True)])
        overdue_schedules = active_schedules.filtered(lambda schedule: schedule.is_overdue)

        # A calendar 7-day window is meaningful only for time-based
        # schedules. Meter-based schedules cannot reliably be converted
        # to days without an expected daily usage value.
        due_next_7_days = Schedule.search_count([
            ('active', '=', True),
            ('schedule_by_time', '=', True),
            ('next_maintenance_date', '>=', today),
            ('next_maintenance_date', '<=', week_end),
        ])

        data = {
            'today': fields.Date.to_string(today),
            'kpis': {
                'open_jobs': count('workshop.job.sheet', open_job_domain),
                'diagnosis': count('workshop.job.sheet', diagnosis_domain),
                'awaiting_approval': count('workshop.job.sheet', approval_domain),
                'completed_today': count('workshop.job.sheet', done_today_domain),
                'work_orders_progress': count(
                    'workshop.work.order', wo_domain + [('state', '=', 'in_progress')]
                ),
                'pending_demands': count(
                    'spare.part.demand', demand_domain + [('state', '=', 'draft')]
                ),
                'allocated_parts': count(
                    'spare.part.allocation', allocation_domain + [('state', '=', 'allocated')]
                ),
                'issued_parts': count(
                    'spare.part.allocation', allocation_domain + [('state', '=', 'issued')]
                ),
            },
            'job_status': [
                {'key': 'draft', 'label': _('Draft'),
                 'value': count('workshop.job.sheet', job_domain + [('state', '=', 'draft')])},
                {'key': 'diagnosis', 'label': _('Diagnosis'),
                 'value': count('workshop.job.sheet', diagnosis_domain)},
                {'key': 'approved', 'label': _('Approved'),
                 'value': count('workshop.job.sheet', approval_domain)},
                {'key': 'done', 'label': _('Done'),
                 'value': count('workshop.job.sheet', job_domain + [('state', '=', 'done')])},
            ],
            'work_order_status': [
                {'key': 'draft', 'label': _('Draft'),
                 'value': count('workshop.work.order', wo_domain + [('state', '=', 'draft')])},
                {'key': 'in_progress', 'label': _('In Progress'),
                 'value': count('workshop.work.order', wo_domain + [('state', '=', 'in_progress')])},
                {'key': 'done', 'label': _('Done'),
                 'value': count('workshop.work.order', wo_domain + [('state', '=', 'done')])},
                {'key': 'cancel', 'label': _('Cancelled'),
                 'value': count('workshop.work.order', wo_domain + [('state', '=', 'cancel')])},
            ],
            'maintenance': {
                'overdue': len(overdue_schedules),
                'due_next_7_days': due_next_7_days,
            },
            'recent_jobs': [],
            'workshops': [
                {'id': branch.id, 'name': branch.name}
                for branch in self.env['workshop.branch'].search([], order='name')
            ],
        }

        recent = self.env['workshop.job.sheet'].search(
            job_domain, order='date desc, id desc', limit=8
        )

        state_selection = dict(self._fields['state'].selection)
        entry_type_field = self._fields.get('entry_type')
        entry_type_selection = dict(entry_type_field.selection) if entry_type_field else {}

        data['recent_jobs'] = [{
            'id': job.id,
            'name': job.name,
            'date': fields.Date.to_string(job.date) if job.date else '',
            'vehicle': job.vehicle_id.display_name if job.vehicle_id else '',
            'workshop': job.workshop_id.display_name if job.workshop_id else '',
            'state': job.state,
            'state_label': state_selection.get(job.state, job.state),
            'entry_type': job.entry_type if entry_type_field else 'general',
            'entry_type_label': (
                entry_type_selection.get(job.entry_type, job.entry_type)
                if entry_type_field else 'General Workshop Job'
            ),
        } for job in recent]

        return data
