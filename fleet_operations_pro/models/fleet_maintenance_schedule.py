# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import timedelta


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
        for schedule in self:
            if schedule.schedule_by_time and schedule.last_maintenance_date:
                t = schedule.interval_type
                n = schedule.interval_number
                if t == 'days':
                    delta = timedelta(days=n)
                elif t == 'weeks':
                    delta = timedelta(weeks=n)
                elif t == 'months':
                    delta = timedelta(days=n * 30)
                elif t == 'years':
                    delta = timedelta(days=n * 365)
                else:
                    delta = timedelta(days=30)
                schedule.next_maintenance_date = schedule.last_maintenance_date + delta
            else:
                schedule.next_maintenance_date = False

    @api.depends('last_maintenance_odometer', 'odometer_interval',
                 'schedule_by_odometer')
    def _compute_next_maintenance_odometer(self):
        for schedule in self:
            if schedule.schedule_by_odometer and schedule.last_maintenance_odometer:
                schedule.next_maintenance_odometer = (
                    schedule.last_maintenance_odometer + schedule.odometer_interval
                )
            else:
                schedule.next_maintenance_odometer = 0.0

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

    def action_create_maintenance(self):
        """Manually create a maintenance record from this schedule."""
        self.ensure_one()
        if self.apply_to_all_vehicles:
            raise ValidationError(
                _('Cannot create maintenance from a schedule that applies to all vehicles. '
                  'Create individual maintenance records per vehicle.')
            )
        maintenance = self.env['fleet.maintenance'].create({
            'vehicle_id': self.vehicle_id.id,
            'maintenance_type_id': self.maintenance_type_id.id,
            'schedule_id': self.id,
            'description': self.description or f'Scheduled {self.maintenance_type_id.name}',
            'date': fields.Date.today(),
            'company_id': self.company_id.id,
            'cost': 1,
            'odometer': self.current_vehicle_odometer,
        })
        self.write({
            'last_maintenance_date': fields.Date.today(),
            'last_maintenance_odometer': self.current_vehicle_odometer,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Maintenance Record'),
            'res_model': 'fleet.maintenance',
            'res_id': maintenance.id,
            'view_mode': 'form',
            'target': 'current',
        }

    # ─────────────────────────────────────────────
    # CALLED BY fleet.asset.odometer API SYNC
    # ─────────────────────────────────────────────

    def _trigger_odometer_due_activity(self, new_odometer_value):
        """
        Called by fleet.asset.odometer.action_update_from_api()
        when the API pushes a new reading that crosses the
        next_maintenance_odometer threshold.
        Creates a chatter activity on this schedule and auto-creates
        a workshop job sheet if workshop_management is installed.
        """
        self.ensure_one()
        today = fields.Date.today()

        # Avoid duplicate activity within 24 hours
        existing = self.env['mail.activity'].search([
            ('res_model', '=', 'fleet.maintenance.schedule'),
            ('res_id', '=', self.id),
            ('summary', 'ilike', self.name),
            ('create_date', '>=', fields.Datetime.now() - timedelta(days=1)),
        ], limit=1)
        if existing:
            return

        overdue_by = new_odometer_value - self.next_maintenance_odometer
        meter_label = (
            self.odometer_type_id.name if self.odometer_type_id else 'Odometer'
        )
        vehicle_info = (
            f"Vehicle: {self.vehicle_id.name} ({self.vehicle_id.license_plate})\n"
            if self.vehicle_id else 'Applies to: All Vehicles\n'
        )

        activity_type = self.env.ref(
            'mail.mail_activity_data_todo', raise_if_not_found=False
        )
        self.activity_schedule(
            activity_type_id=activity_type.id if activity_type else False,
            summary=f'🔧 Maintenance Due [{meter_label}]: {self.name}',
            note=(
                f'{vehicle_info}'
                f'Maintenance Type: {self.maintenance_type_id.name}\n'
                f'Due at: {self.next_maintenance_odometer} {meter_label}\n'
                f'Current: {new_odometer_value} {meter_label}\n'
                f'Overdue by: {overdue_by:.1f} units'
            ),
            date_deadline=today,
        )

        # Auto-create workshop job sheet if module is available
        self._auto_create_job_sheet()

    def _auto_create_job_sheet(self):
        """
        Auto-creates a workshop.job.sheet when maintenance is
        triggered by the API odometer sync.
        Skips if an open job sheet already exists for this schedule.
        """
        self.ensure_one()
        if 'workshop.job.sheet' not in self.env:
            return
        if not self.vehicle_id:
            return

        existing_job = self.env['workshop.job.sheet'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('schedule_id', '=', self.id),
            ('state', 'not in', ['done']),
        ], limit=1)
        if existing_job:
            return

        workshop = self.env['workshop.branch'].search([], limit=1)
        meter_label = (
            self.odometer_type_id.name if self.odometer_type_id else 'Odometer'
        )
        self.env['workshop.job.sheet'].create({
            'vehicle_id': self.vehicle_id.id,
            'complaint': (
                f'Scheduled Maintenance Due: {self.name}\n'
                f'Triggered by: {meter_label}'
            ),
            'schedule_id': self.id,
            'workshop_id': workshop.id if workshop else False,
        })

    # ─────────────────────────────────────────────
    # CRON — daily check
    # ─────────────────────────────────────────────

    @api.model
    def _cron_check_maintenance_schedules(self):
        """
        Daily cron: check all active schedules for time-based
        and odometer-based due/overdue conditions.
        Creates activities when thresholds are crossed.
        """
        today = fields.Date.today()
        schedules = self.search([('active', '=', True)])

        for schedule in schedules:
            should_notify = False
            activity_note = []
            priority = 'normal'

            # Time-based check
            if schedule.schedule_by_time and schedule.next_maintenance_date:
                days_until = (schedule.next_maintenance_date - today).days
                if days_until < 0:
                    should_notify = True
                    priority = 'urgent'
                    activity_note.append(
                        f'⚠️ OVERDUE by {abs(days_until)} days!'
                    )
                    activity_note.append(
                        f'Due date: {schedule.next_maintenance_date}'
                    )
                elif days_until <= schedule.reminder_days_before:
                    should_notify = True
                    priority = 'high' if days_until <= 3 else 'normal'
                    activity_note.append(f'Due in {days_until} days')
                    activity_note.append(
                        f'Due date: {schedule.next_maintenance_date}'
                    )

            # Odometer-based check
            if (schedule.schedule_by_odometer
                    and schedule.next_maintenance_odometer
                    and schedule.vehicle_id):
                current = schedule.current_vehicle_odometer
                meter_label = (
                    schedule.odometer_type_id.name
                    if schedule.odometer_type_id else 'km'
                )
                if current:
                    units_until = schedule.next_maintenance_odometer - current
                    if units_until <= 0:
                        should_notify = True
                        priority = 'urgent'
                        activity_note.append(
                            f'⚠️ OVERDUE by {abs(units_until):.0f} {meter_label}!'
                        )
                        activity_note.append(
                            f'Due at: {schedule.next_maintenance_odometer} {meter_label}'
                        )
                    elif units_until <= 500:
                        should_notify = True
                        priority = 'high'
                        activity_note.append(
                            f'Due in {units_until:.0f} {meter_label}'
                        )
                        activity_note.append(
                            f'Current: {current:.0f} {meter_label}'
                        )

            if should_notify and schedule.auto_create_activity:
                recent = self.env['mail.activity'].search([
                    ('res_model', '=', 'fleet.maintenance.schedule'),
                    ('res_id', '=', schedule.id),
                    ('summary', 'ilike', schedule.name),
                    ('create_date', '>=',
                     fields.Datetime.now() - timedelta(days=7)),
                ], limit=1)

                if not recent:
                    activity_type = self.env.ref(
                        'mail.mail_activity_data_todo', raise_if_not_found=False
                    )
                    vehicle_info = (
                        f"Vehicle: {schedule.vehicle_id.name} "
                        f"({schedule.vehicle_id.license_plate})\n"
                        if schedule.vehicle_id else 'Applies to: All Vehicles\n'
                    )
                    schedule.activity_schedule(
                        activity_type_id=activity_type.id if activity_type else False,
                        summary=f'🔧 Scheduled Maintenance Due: {schedule.name}',
                        note=(
                            vehicle_info
                            + f'Maintenance Type: '
                              f'{schedule.maintenance_type_id.name}\n\n'
                            + '\n'.join(activity_note)
                        ),
                        date_deadline=(
                            schedule.next_maintenance_date
                            if schedule.schedule_by_time else today
                        ),
                    )
