# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import timedelta
from dateutil.relativedelta import relativedelta


class FleetMaintenanceSchedule(models.Model):
    _name = 'fleet.maintenance.schedule'
    _description = 'Fleet Maintenance Schedule'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, name'

    # ─────────────────────────────────────────────
    # BASIC INFO
    # ─────────────────────────────────────────────
    name = fields.Char(
        string='Schedule Name', required=True, tracking=True,
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='Vehicle',
        ondelete='cascade', tracking=True,
    )
    maintenance_type_id = fields.Many2one(
        'fleet.maintenance.type', string='Maintenance Type',
        required=True, tracking=True,
    )
    description = fields.Text()
    priority = fields.Selection([
        ('0', 'Low'), ('1', 'Medium'), ('2', 'High'), ('3', 'Very High'),
    ], default='1', tracking=True)

    # ─────────────────────────────────────────────
    # ODOMETER TYPE — NEW
    # Which meter drives this schedule (KM, HR, FE HR, BE HR)
    # ─────────────────────────────────────────────
    odometer_type_id = fields.Many2one(
        'fleet.odometer.type',
        string='Odometer Meter',
        tracking=True,
        help='Select which meter type triggers this schedule.\n'
             'e.g. KM Meter for distance-based, Hr Meter for hour-based.\n'
             'Leave blank to use the vehicle\'s main odometer field.',
    )
    odometer_type_uom = fields.Selection(
        related='odometer_type_id.uom',
        string='Meter UOM',
        store=True,
        readonly=True,
    )

    # ─────────────────────────────────────────────
    # CURRENT METER VALUE — reads from fleet.asset.odometer
    # ─────────────────────────────────────────────
    current_vehicle_odometer = fields.Float(
        string='Current Meter Reading',
        compute='_compute_current_meter_value',
        store=False,
        help='Current reading from the linked odometer meter.\n'
             'If no odometer type selected, reads from vehicle.odometer.',
    )

    # ─────────────────────────────────────────────
    # TIME-BASED SCHEDULE
    # ─────────────────────────────────────────────
    schedule_by_time = fields.Boolean(
        string='Schedule by Time', default=False, tracking=True,
    )
    interval_number = fields.Integer(string='Interval', default=1)
    interval_value = fields.Integer(string='Interval Value', default=1)
    interval_type = fields.Selection([
        ('days', 'Days'), ('weeks', 'Weeks'),
        ('months', 'Months'), ('years', 'Years'),
    ], string='Interval Unit', default='months')
    last_maintenance_date = fields.Date(string='Last Maintenance Date')
    next_maintenance_date = fields.Date(
        string='Next Maintenance Date',
        compute='_compute_next_maintenance_date',
        store=True,
    )
    days_until_due = fields.Integer(
        string='Days Until Due',
        compute='_compute_days_until_due',
        store=False,
    )

    # ─────────────────────────────────────────────
    # ODOMETER-BASED SCHEDULE
    # ─────────────────────────────────────────────
    schedule_by_odometer = fields.Boolean(
        string='Schedule by Odometer', default=False, tracking=True,
    )
    odometer_interval = fields.Integer(
        string='Odometer Interval',
        default=5000,
        help='Units between maintenance (km or hours depending on meter type).',
    )
    last_maintenance_odometer = fields.Float(string='Last Maintenance Odometer')
    next_maintenance_odometer = fields.Float(
        string='Next Maintenance Odometer',
        compute='_compute_next_maintenance_odometer',
        store=True,
    )
    km_until_due = fields.Float(
        string='Units Until Due',
        compute='_compute_km_until_due',
        store=False,
        help='How many km / hours remaining until maintenance is due.',
    )

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    is_overdue = fields.Boolean(
        string='Overdue',
        compute='_compute_overdue_status',
        store=False,
    )

    # ─────────────────────────────────────────────
    # CONFIG
    # ─────────────────────────────────────────────
    auto_create_activity = fields.Boolean(
        string='Auto-create Activity', default=True,
    )
    reminder_days_before = fields.Integer(
        string='Reminder Days Before', default=7,
    )
    apply_to_all_vehicles = fields.Boolean(
        string='Apply to All Vehicles', default=False,
    )
    active = fields.Boolean(default=True)
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(
        'res.company', required=True, default=lambda self: self.env.company,
    )
    notes = fields.Text()
    assigned_mechanic = fields.Char(string='Assigned Mechanic', tracking=True)

    # ─────────────────────────────────────────────
    # RELATED MAINTENANCE RECORDS
    # ─────────────────────────────────────────────
    maintenance_ids = fields.One2many(
        'fleet.maintenance', 'schedule_id', string='Maintenance Records',
    )
    maintenance_count = fields.Integer(
        compute='_compute_maintenance_count', store=False,
    )
    job_sheet_count = fields.Integer(
        string='Job Sheets',
        compute='_compute_job_sheet_count',
        store=False,
    )

    _sql_constraints = [
        ('interval_number_positive',
         'CHECK(interval_number > 0)',
         'Interval number must be positive!'),
        ('odometer_interval_positive',
         'CHECK(odometer_interval > 0)',
         'Odometer interval must be positive!'),
        ('at_least_one_schedule_type',
         'CHECK(schedule_by_time = true OR schedule_by_odometer = true)',
         'At least one scheduling method must be enabled!'),
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    def _compute_current_meter_value(self):
        """
        NEW: reads from fleet.asset.odometer when odometer_type_id is set.
        Falls back to vehicle.odometer if no type is configured.
        This means the schedule correctly tracks HR meters, FE HR meters etc.
        """
        for schedule in self:
            if not schedule.vehicle_id:
                schedule.current_vehicle_odometer = 0.0
                continue

            if schedule.odometer_type_id:
                # Read from the specific meter type on this vehicle
                meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', schedule.vehicle_id.id),
                    ('odometer_type_id', '=', schedule.odometer_type_id.id),
                ], limit=1)
                schedule.current_vehicle_odometer = meter.current_value if meter else 0.0
            else:
                # Fallback: use primary meter or vehicle.odometer
                primary_meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', schedule.vehicle_id.id),
                    ('is_primary', '=', True),
                ], limit=1)
                schedule.current_vehicle_odometer = (
                    primary_meter.current_value
                    if primary_meter
                    else schedule.vehicle_id.odometer
                )

    @api.depends('last_maintenance_date', 'interval_number',
                 'interval_type', 'schedule_by_time')
    def _compute_next_maintenance_date(self):
        today = fields.Date.today()
        for schedule in self:
            if not schedule.schedule_by_time or not schedule.interval_number:
                schedule.next_maintenance_date = False
                continue

            base_date = schedule.last_maintenance_date or today
            n = schedule.interval_number
            interval_type = schedule.interval_type or 'months'
            if interval_type == 'days':
                next_date = base_date + relativedelta(days=n)
            elif interval_type == 'weeks':
                next_date = base_date + relativedelta(weeks=n)
            elif interval_type == 'months':
                next_date = base_date + relativedelta(months=n)
            elif interval_type == 'years':
                next_date = base_date + relativedelta(years=n)
            else:
                next_date = base_date + relativedelta(months=n)

            schedule.next_maintenance_date = next_date

    @api.depends('last_maintenance_odometer', 'odometer_interval',
                 'schedule_by_odometer', 'vehicle_id', 'odometer_type_id')
    def _compute_next_maintenance_odometer(self):
        for schedule in self:
            if not schedule.schedule_by_odometer or not schedule.odometer_interval:
                schedule.next_maintenance_odometer = 0.0
                continue

            base_value = schedule.last_maintenance_odometer
            if not base_value and schedule.vehicle_id:
                base_value = schedule.current_vehicle_odometer
            schedule.next_maintenance_odometer = (base_value or 0.0) + schedule.odometer_interval

    @api.depends('next_maintenance_date', 'next_maintenance_odometer',
                 'schedule_by_time', 'schedule_by_odometer',
                 'vehicle_id')
    def _compute_overdue_status(self):
        today = fields.Date.today()
        for schedule in self:
            overdue = False
            if schedule.schedule_by_time and schedule.next_maintenance_date:
                if schedule.next_maintenance_date < today:
                    overdue = True
            if schedule.schedule_by_odometer and schedule.next_maintenance_odometer:
                current = schedule.current_vehicle_odometer
                if current and current >= schedule.next_maintenance_odometer:
                    overdue = True
            schedule.is_overdue = overdue

    @api.depends('next_maintenance_date')
    def _compute_days_until_due(self):
        today = fields.Date.today()
        for schedule in self:
            if schedule.next_maintenance_date:
                schedule.days_until_due = (schedule.next_maintenance_date - today).days
            else:
                schedule.days_until_due = 0

    @api.depends('next_maintenance_odometer')
    def _compute_km_until_due(self):
        """
        FIXED: now reads current meter value from fleet.asset.odometer
        via _compute_current_meter_value logic instead of vehicle.odometer only.
        """
        for schedule in self:
            if schedule.next_maintenance_odometer:
                current = schedule.current_vehicle_odometer
                schedule.km_until_due = schedule.next_maintenance_odometer - current
            else:
                schedule.km_until_due = 0.0

    @api.depends('maintenance_ids')
    def _compute_maintenance_count(self):
        for schedule in self:
            schedule.maintenance_count = len(schedule.maintenance_ids)

    def _compute_job_sheet_count(self):
        JobSheet = self.env.get('workshop.job.sheet')
        for schedule in self:
            if not JobSheet:
                schedule.job_sheet_count = 0
                continue
            schedule.job_sheet_count = JobSheet.search_count([
                ('schedule_id', '=', schedule.id),
            ])

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('schedule_by_time', 'schedule_by_odometer')
    def _check_schedule_type(self):
        for schedule in self:
            if not schedule.schedule_by_time and not schedule.schedule_by_odometer:
                raise ValidationError(
                    _('At least one scheduling method (time or odometer) must be enabled!')
                )

    @api.constrains('vehicle_id', 'apply_to_all_vehicles')
    def _check_vehicle_or_all(self):
        for schedule in self:
            if not schedule.vehicle_id and not schedule.apply_to_all_vehicles:
                raise ValidationError(
                    _('Select a vehicle or check "Apply to All Vehicles".')
                )

    # ─────────────────────────────────────────────
    # ACTIONS
    # ─────────────────────────────────────────────

    def _get_open_maintenance(self, vehicle):
        self.ensure_one()
        return self.env['fleet.maintenance'].search([
            ('vehicle_id', '=', vehicle.id),
            ('schedule_id', '=', self.id),
            ('state', 'in', ['scheduled', 'in_progress']),
        ], order='id desc', limit=1)

    def _create_maintenance_for_vehicle(self, vehicle, triggered_by='schedule'):
        self.ensure_one()
        if not vehicle:
            return self.env['fleet.maintenance']

        existing = self._get_open_maintenance(vehicle)
        if existing:
            self._create_job_sheet_for_maintenance(existing, triggered_by=triggered_by)
            return existing

        maintenance = self.env['fleet.maintenance'].create({
            'vehicle_id': vehicle.id,
            'maintenance_type_id': self.maintenance_type_id.id,
            'schedule_id': self.id,
            'description': self.description or _('Scheduled %s') % self.maintenance_type_id.name,
            'date': fields.Date.today(),
            'cost': 0.0,
            'odometer': self._get_vehicle_meter_value(vehicle),
            'project_id': vehicle.project_id.id if vehicle.project_id else False,
            'notes': self.notes,
        })
        maintenance.message_post(
            body=_(
                'Maintenance created from schedule <b>%s</b>. '
                'The schedule will be updated only after maintenance is completed.'
            ) % self.display_name
        )
        self._create_job_sheet_for_maintenance(maintenance, triggered_by=triggered_by)
        return maintenance

    def _get_vehicle_meter_value(self, vehicle):
        self.ensure_one()
        if self.odometer_type_id:
            meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', vehicle.id),
                ('odometer_type_id', '=', self.odometer_type_id.id),
            ], limit=1)
            return meter.current_value if meter else 0.0
        primary_meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', vehicle.id),
            ('is_primary', '=', True),
        ], limit=1)
        return primary_meter.current_value if primary_meter else vehicle.odometer or 0.0

    def _create_job_sheet_for_maintenance(self, maintenance, triggered_by='schedule'):
        self.ensure_one()
        JobSheet = self.env.get('workshop.job.sheet')
        if not JobSheet or not maintenance or not maintenance.vehicle_id:
            return self.env['workshop.job.sheet'] if JobSheet else False

        existing = JobSheet.search([
            ('vehicle_id', '=', maintenance.vehicle_id.id),
            ('maintenance_id', '=', maintenance.id),
            ('state', '!=', 'done'),
        ], limit=1)
        if existing:
            return existing

        vehicle = maintenance.vehicle_id
        workshop = vehicle.workshop_id if 'workshop_id' in vehicle._fields else False
        used_fallback = False
        if not workshop:
            workshop = self.env['workshop.branch'].search([], limit=1)
            used_fallback = bool(workshop)
        if not workshop:
            maintenance.message_post(
                body=_(
                    'Workshop Job Sheet was not created because no Workshop Branch is configured. '
                    'Create a branch and create the Job Sheet manually.'
                )
            )
            return False

        meter_label = self.odometer_type_id.name if self.odometer_type_id else _('Odometer')
        job = JobSheet.create({
            'vehicle_id': maintenance.vehicle_id.id,
            'complaint': _(
                'Scheduled Maintenance: %s\nTriggered by: %s'
            ) % (self.name, triggered_by),
            'schedule_id': self.id,
            'maintenance_id': maintenance.id,
            'workshop_id': workshop.id,
            'current_odometer': maintenance.odometer,
        })
        job.message_post(
            body=_(
                'Job Sheet created from Fleet Maintenance <b>%s</b> (%s meter).'
            ) % (maintenance.display_name, meter_label)
        )
        if used_fallback:
            maintenance.message_post(body=_(
                'Job sheet %s used workshop "%s" because the vehicle has no home workshop.',
                job.display_name,
                workshop.display_name,
            ))
        return job

    def action_create_maintenance(self):
        self.ensure_one()
        if self.apply_to_all_vehicles:
            raise ValidationError(
                _('Use the scheduled/cron process for schedules applied to all vehicles. '
                  'Manual creation is available only for a vehicle-specific schedule.')
            )
        if not self.vehicle_id:
            raise ValidationError(_('Please select a vehicle first.'))

        maintenance = self._create_maintenance_for_vehicle(
            self.vehicle_id, triggered_by='manual schedule action'
        )
        return {
            'type': 'ir.actions.act_window',
            'name': _('Maintenance Record'),
            'res_model': 'fleet.maintenance',
            'res_id': maintenance.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_view_job_sheets(self):
        self.ensure_one()
        if 'workshop.job.sheet' not in self.env:
            raise ValidationError(
                _('Workshop Management is not installed. Install it to view Job Sheets.')
            )
        return {
            'name': _('Job Sheets'),
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.job.sheet',
            'view_mode': 'list,form',
            'domain': [('schedule_id', '=', self.id)],
            'context': {'default_schedule_id': self.id},
        }

    # ─────────────────────────────────────────────
    # CALLED BY fleet.asset.odometer API SYNC
    # ─────────────────────────────────────────────

    def _trigger_odometer_due_activity(self, new_odometer_value):
        self.ensure_one()
        today = fields.Date.today()
        if not self.active or not self.vehicle_id or not self.schedule_by_odometer:
            return False
        if not self.next_maintenance_odometer or new_odometer_value < self.next_maintenance_odometer:
            return False

        # Create the official maintenance transaction first.
        maintenance = self._create_maintenance_for_vehicle(
            self.vehicle_id, triggered_by='odometer/API'
        )

        if self.auto_create_activity:
            activity_type = self.env.ref(
                'mail.mail_activity_data_todo', raise_if_not_found=False
            )
            meter_label = self.odometer_type_id.name if self.odometer_type_id else _('Odometer')
            existing_activity = self.env['mail.activity'].search([
                ('res_model', '=', 'fleet.maintenance'),
                ('res_id', '=', maintenance.id),
                ('summary', 'ilike', _('Maintenance Due')),
            ], limit=1)
            if not existing_activity:
                maintenance.activity_schedule(
                    activity_type_id=activity_type.id if activity_type else False,
                    summary=_('Maintenance Due: %s') % self.name,
                    note=(
                        _('Schedule: %s\nVehicle: %s (%s)\nDue at: %.1f %s\nCurrent: %.1f %s')
                        % (
                            self.name, self.vehicle_id.name, self.vehicle_id.license_plate or '-',
                            self.next_maintenance_odometer, meter_label,
                            new_odometer_value, meter_label,
                        )
                    ),
                    date_deadline=today,
                )
        return maintenance

    def _cron_check_maintenance_schedules(self):
        today = fields.Date.today()
        schedules = self.search([('active', '=', True)])

        for schedule in schedules:
            vehicles = (
                schedule.vehicle_id
                if schedule.vehicle_id
                else self.env['fleet.vehicle'].search([
                    ('active', '=', True),
                    ('company_id', '=', schedule.company_id.id),
                ])
                if schedule.apply_to_all_vehicles
                else self.env['fleet.vehicle']
            )

            for vehicle in vehicles:
                current_meter = schedule._get_vehicle_meter_value(vehicle)
                due_by_date = (
                    schedule.schedule_by_time
                    and schedule.next_maintenance_date
                    and schedule.next_maintenance_date <= today
                )
                due_by_meter = (
                    schedule.schedule_by_odometer
                    and schedule.next_maintenance_odometer
                    and current_meter >= schedule.next_maintenance_odometer
                )

                # Reminder only; do not create a maintenance transaction early.
                if schedule.auto_create_activity:
                    reminder = False
                    notes = []
                    priority = 'normal'
                    deadline = today

                    if schedule.schedule_by_time and schedule.next_maintenance_date:
                        days_until = (schedule.next_maintenance_date - today).days
                        if days_until <= schedule.reminder_days_before:
                            reminder = True
                            priority = 'urgent' if days_until < 0 else ('high' if days_until <= 3 else 'normal')
                            notes.append(_('Due date: %s') % schedule.next_maintenance_date)
                            if days_until < 0:
                                notes.append(_('Overdue by %s days') % abs(days_until))
                            else:
                                notes.append(_('Due in %s days') % days_until)
                            deadline = schedule.next_maintenance_date

                    if schedule.schedule_by_odometer and schedule.next_maintenance_odometer:
                        units_until = schedule.next_maintenance_odometer - current_meter
                        if units_until <= 500:
                            reminder = True
                            if units_until <= 0:
                                priority = 'urgent'
                                notes.append(_('Overdue by %.1f units') % abs(units_until))
                            else:
                                priority = 'high'
                                notes.append(_('Due in %.1f units') % units_until)
                            notes.append(
                                _('Due at: %.1f %s') % (
                                    schedule.next_maintenance_odometer,
                                    schedule.odometer_type_id.name if schedule.odometer_type_id else _('km'),
                                )
                            )

                    if reminder:
                        existing = self.env['mail.activity'].search([
                            ('res_model', '=', 'fleet.maintenance.schedule'),
                            ('res_id', '=', schedule.id),
                            ('summary', 'ilike', schedule.name),
                            ('create_date', '>=', fields.Datetime.now() - timedelta(days=1)),
                        ], limit=1)
                        if not existing:
                            activity_type = self.env.ref(
                                'mail.mail_activity_data_todo', raise_if_not_found=False
                            )
                            schedule.activity_schedule(
                                activity_type_id=activity_type.id if activity_type else False,
                                summary=_('Scheduled Maintenance: %s') % schedule.name,
                                note=(
                                    _('Vehicle: %s (%s)\nMaintenance Type: %s\n%s')
                                    % (
                                        vehicle.name, vehicle.license_plate or '-',
                                        schedule.maintenance_type_id.name, '\n'.join(notes),
                                    )
                                ),
                                date_deadline=deadline,
                            )

                # Create the official maintenance only when actually due.
                if due_by_date or due_by_meter:
                    schedule._create_maintenance_for_vehicle(
                        vehicle, triggered_by='daily maintenance schedule cron'
                    )

        return True

