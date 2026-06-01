# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class FleetAssetOdometer(models.Model):
    """
    One vehicle can have multiple odometer meters (KM, HR, FE HR, BE HR).
    Lines are auto-created/removed when the user changes
    odometer_type_ids on fleet.vehicle.

    Rules:
      - is_api_driven  → only Admin can manually update current_value
      - is_primary     → only ONE per vehicle; used for fuel log mileage

    History:
      Every change to current_value automatically creates a record
      in fleet.asset.odometer.history with previous value, new value,
      source (api/manual/work_order/log_sheet), and who made the change.
    """
    _name = 'fleet.asset.odometer'
    _description = 'Fleet Asset Odometer'
    _inherit = ['mail.thread']
    _order = 'vehicle_id, is_primary desc, sequence'

    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        ondelete='cascade',
        index=True,
    )
    odometer_type_id = fields.Many2one(
        'fleet.odometer.type',
        string='Meter Type',
        required=True,
        ondelete='restrict',
    )
    name = fields.Char(
        string='Meter Name',
        related='odometer_type_id.name',
        store=True,
    )
    uom = fields.Selection(
        related='odometer_type_id.uom',
        string='Unit',
        store=True,
    )
    current_value = fields.Float(
        string='Current Reading',
        digits=(16, 2),
        tracking=True,
    )
    last_updated = fields.Datetime(
        string='Last Updated',
        readonly=True,
    )
    is_api_driven = fields.Boolean(
        string='API Driven',
        default=False,
        tracking=True,
        help='If enabled, only Admin users can manually update this meter.\n'
             'It will be updated automatically via the Castlematic API.',
    )
    is_primary = fields.Boolean(
        string='Primary Meter',
        default=False,
        tracking=True,
        help='The primary meter is used for fuel log mileage calculations.\n'
             'Only one meter per vehicle can be primary.',
    )
    sequence = fields.Integer(default=10)

    # One2many to history
    history_ids = fields.One2many(
        'fleet.asset.odometer.history',
        'odometer_id',
        string='Reading History',
    )
    history_count = fields.Integer(
        compute='_compute_history_count',
        string='History Count',
    )

    _sql_constraints = [
        (
            'vehicle_type_unique',
            'unique(vehicle_id, odometer_type_id)',
            'Each vehicle can only have one meter of each type!',
        ),
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    def _compute_history_count(self):
        for rec in self:
            rec.history_count = len(rec.history_ids)

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('is_primary', 'vehicle_id')
    def _check_single_primary(self):
        for rec in self:
            if rec.is_primary:
                other = self.search([
                    ('vehicle_id', '=', rec.vehicle_id.id),
                    ('is_primary', '=', True),
                    ('id', '!=', rec.id),
                ])
                if other:
                    raise ValidationError(
                        _('Vehicle "%s" already has a primary meter (%s). '
                          'Please unset it before setting a new one.')
                        % (rec.vehicle_id.name, other[0].name)
                    )

    # ─────────────────────────────────────────────
    # WRITE — protection + history
    # ─────────────────────────────────────────────

    def write(self, vals):
        """
        1. Prevent non-Admin users from manually editing current_value
           on API-driven meters.
        2. Before writing, capture previous values for each record
           so we can create history entries after the write.
        3. Create fleet.asset.odometer.history for every change.
        """
        if 'current_value' in vals:
            for rec in self:
                if rec.is_api_driven and \
                        not self.env.user.has_group('base.group_system'):
                    raise ValidationError(
                        _('Meter "%s" on vehicle "%s" is API-driven.\n'
                          'Only Admin users can update it manually.')
                        % (rec.name, rec.vehicle_id.name)
                    )

            # Capture old values BEFORE write
            old_values = {rec.id: rec.current_value for rec in self}
            vals['last_updated'] = fields.Datetime.now()

            result = super().write(vals)

            # Create history entries AFTER write
            for rec in self:
                old_val = old_values.get(rec.id, 0.0)
                new_val = rec.current_value
                if new_val != old_val:
                    self.env['fleet.asset.odometer.history'].sudo().create({
                        'odometer_id': rec.id,
                        'vehicle_id': rec.vehicle_id.id,
                        'odometer_type_id': rec.odometer_type_id.id,
                        'previous_value': old_val,
                        'new_value': new_val,
                        'delta': new_val - old_val,
                        'source': 'manual',
                        'updated_by': self.env.user.id,
                        'recorded_at': fields.Datetime.now(),
                    })
            return result

        return super().write(vals)

    # ─────────────────────────────────────────────
    # API UPDATE (called by cron — bypasses protection)
    # ─────────────────────────────────────────────

    def action_update_from_api(self, new_value):
        """
        Called by the API sync cron.
        Uses sudo() to bypass the Admin restriction.
        Creates history with source='api'.
        Triggers maintenance schedule checks after update.
        """
        self.ensure_one()
        old_value = self.current_value

        self.sudo().write({
            'current_value': new_value,
            'last_updated': fields.Datetime.now(),
        })

        if new_value != old_value:
            # Create history with source = api
            self.env['fleet.asset.odometer.history'].sudo().create({
                'odometer_id': self.id,
                'vehicle_id': self.vehicle_id.id,
                'odometer_type_id': self.odometer_type_id.id,
                'previous_value': old_value,
                'new_value': new_value,
                'delta': new_value - old_value,
                'source': 'api',
                'updated_by': self.env.user.id,
                'recorded_at': fields.Datetime.now(),
            })
            self._check_maintenance_schedules(new_value)

    def action_update_from_work_order(self, new_value, work_order_ref=''):
        """
        Called by workshop.work.order on completion.
        Uses sudo() since workshop users cannot normally edit API meters.
        Creates history with source='work_order'.
        """
        self.ensure_one()
        old_value = self.current_value

        self.sudo().write({
            'current_value': new_value,
            'last_updated': fields.Datetime.now(),
        })

        if new_value != old_value:
            self.env['fleet.asset.odometer.history'].sudo().create({
                'odometer_id': self.id,
                'vehicle_id': self.vehicle_id.id,
                'odometer_type_id': self.odometer_type_id.id,
                'previous_value': old_value,
                'new_value': new_value,
                'delta': new_value - old_value,
                'source': 'work_order',
                'reference': work_order_ref,
                'updated_by': self.env.user.id,
                'recorded_at': fields.Datetime.now(),
            })
            self._check_maintenance_schedules(new_value)

    def action_update_from_log_sheet(self, new_value, log_sheet_ref=''):
        """
        Called by fleet.log.sheet on action_done.
        Creates history with source='log_sheet'.
        """
        self.ensure_one()
        old_value = self.current_value

        self.sudo().write({
            'current_value': new_value,
            'last_updated': fields.Datetime.now(),
        })

        if new_value != old_value:
            self.env['fleet.asset.odometer.history'].sudo().create({
                'odometer_id': self.id,
                'vehicle_id': self.vehicle_id.id,
                'odometer_type_id': self.odometer_type_id.id,
                'previous_value': old_value,
                'new_value': new_value,
                'delta': new_value - old_value,
                'source': 'log_sheet',
                'reference': log_sheet_ref,
                'updated_by': self.env.user.id,
                'recorded_at': fields.Datetime.now(),
            })

    def _check_maintenance_schedules(self, new_odometer_value):
        self.ensure_one()
        schedules = self.env['fleet.maintenance.schedule'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('active', '=', True),
            ('schedule_by_odometer', '=', True),
            ('odometer_type_id', '=', self.odometer_type_id.id),
        ])
        for schedule in schedules:
            if (schedule.next_maintenance_odometer and
                    new_odometer_value >= schedule.next_maintenance_odometer):
                schedule._trigger_odometer_due_activity(new_odometer_value)

    # ─────────────────────────────────────────────
    # SMART BUTTON ACTION
    # ─────────────────────────────────────────────

    def action_view_history(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Odometer History — %s') % self.name,
            'res_model': 'fleet.asset.odometer.history',
            'view_mode': 'list,form',
            'domain': [('odometer_id', '=', self.id)],
            'context': {'default_odometer_id': self.id},
        }


# ─────────────────────────────────────────────────────────────────────────────
# HISTORY MODEL
# ─────────────────────────────────────────────────────────────────────────────

class FleetAssetOdometerHistory(models.Model):
    """
    Immutable audit log of every current_value change on a
    fleet.asset.odometer record.

    Created automatically by:
      - write()                    → source = manual
      - action_update_from_api()   → source = api
      - action_update_from_work_order() → source = work_order
      - action_update_from_log_sheet()  → source = log_sheet

    Records are read-only — never deleted manually.
    """
    _name = 'fleet.asset.odometer.history'
    _description = 'Fleet Asset Odometer History'
    _order = 'recorded_at desc, id desc'
    # No mail.thread — this is a pure audit log, not a collaborative record

    odometer_id = fields.Many2one(
        'fleet.asset.odometer',
        string='Meter',
        required=True,
        ondelete='cascade',
        index=True,
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        index=True,
        ondelete='cascade',
    )
    odometer_type_id = fields.Many2one(
        'fleet.odometer.type',
        string='Meter Type',
        ondelete='set null',
    )
    uom = fields.Selection(
        related='odometer_type_id.uom',
        string='Unit',
        store=True,
        readonly=True,
    )
    previous_value = fields.Float(
        string='Previous Reading',
        digits=(16, 2),
        readonly=True,
    )
    new_value = fields.Float(
        string='New Reading',
        digits=(16, 2),
        readonly=True,
    )
    delta = fields.Float(
        string='Change',
        digits=(16, 2),
        readonly=True,
        help='New Reading − Previous Reading',
    )
    source = fields.Selection([
        ('api',        'API Sync'),
        ('manual',     'Manual Entry'),
        ('work_order', 'Work Order'),
        ('log_sheet',  'Log Sheet'),
    ], string='Source', required=True, readonly=True, default='manual')
    reference = fields.Char(
        string='Reference',
        readonly=True,
        help='Work order or log sheet reference number.',
    )
    recorded_at = fields.Datetime(
        string='Recorded At',
        required=True,
        readonly=True,
        default=fields.Datetime.now,
        index=True,
    )
    updated_by = fields.Many2one(
        'res.users',
        string='Updated By',
        readonly=True,
        default=lambda self: self.env.user,
    )

    # ─────────────────────────────────────────────
    # Prevent editing / deletion of history records
    # ─────────────────────────────────────────────

    def write(self, vals):
        raise ValidationError(
            _('Odometer history records are read-only and cannot be modified.')
        )

    def unlink(self):
        if not self.env.user.has_group('base.group_system'):
            raise ValidationError(
                _('Only Admin users can delete odometer history records.')
            )
        return super().unlink()
