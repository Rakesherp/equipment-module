# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class WorkshopWorkOrder(models.Model):
    _name = "workshop.work.order"
    _description = "Workshop Work Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char(string='Work Order', default='New', tracking=True)

    job_sheet_id = fields.Many2one(
        'workshop.job.sheet', required=True, tracking=True,
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle', required=True, tracking=True,
    )
    project_id = fields.Many2one(
        'project.project', related='vehicle_id.project_id', store=True,
    )
    workshop_id = fields.Many2one('workshop.branch')
    technician_id = fields.Many2one('hr.employee', tracking=True)

    start_date = fields.Datetime()
    end_date = fields.Datetime()

    # ─────────────────────────────────────────────
    # ODOMETER — NEW
    # ─────────────────────────────────────────────

    # The primary fleet.asset.odometer line for this vehicle
    primary_meter_id = fields.Many2one(
        'fleet.asset.odometer',
        string='Primary Meter',
        compute='_compute_primary_meter',
        store=False,
    )
    # Display: KM Meter / Hr Meter / etc.
    primary_meter_type = fields.Char(
        string='Meter Type',
        compute='_compute_primary_meter',
        store=False,
    )
    # Display: km / hr
    primary_meter_uom = fields.Char(
        string='Meter UOM',
        compute='_compute_primary_meter',
        store=False,
    )
    # Is this meter API-driven?
    primary_meter_api_driven = fields.Boolean(
        string='API Driven Meter',
        compute='_compute_primary_meter',
        store=False,
    )

    # Starting odometer — auto-filled on vehicle selection
    # from primary fleet.asset.odometer current_value
    starting_odometer = fields.Float(
        string='Starting Odometer',
        digits=(16, 2),
        tracking=True,
        help='Odometer reading when the work order was started.\n'
             'Auto-filled from the vehicle\'s primary meter.',
    )

    # Ending odometer — filled by workshop user on completion
    # If meter is API-driven: updates fleet.asset.odometer (sudo)
    # If meter is manual: updates fleet.asset.odometer normally
    ending_odometer = fields.Float(
        string='Ending Odometer / Current Reading',
        digits=(16, 2),
        tracking=True,
        help='Odometer reading at work order completion.\n'
             'This value will be written back to the Asset Odometer '
             'after completion if the date is on or after the last '
             'recorded odometer date.',
    )

    odometer_updated = fields.Boolean(
        string='Odometer Updated',
        readonly=True,
        help='True if ending_odometer was successfully written back '
             'to fleet.asset.odometer.',
    )

    # ─────────────────────────────────────────────
    # MATERIALS
    # ─────────────────────────────────────────────
    line_ids = fields.One2many(
        'workshop.work.order.line', 'work_order_id', string='Materials',
    )
    total_material_cost = fields.Float(
        compute='_compute_total_cost', store=True,
    )
    total_qty = fields.Float(compute='_compute_total_cost', store=True)

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
        ('cancel', 'Cancelled'),
    ], default='draft', tracking=True)

    picking_id = fields.Many2one('stock.picking', readonly=True)

    # ─────────────────────────────────────────────
    # SEQUENCE
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('workshop.work.order')
                    or 'WO'
                )
        return super().create(vals_list)

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    def _compute_primary_meter(self):
        """
        Finds the primary fleet.asset.odometer line for the vehicle.
        If no primary meter is set, falls back to the first available meter.
        Exposes meter type name, UOM, and whether it is API-driven.
        """
        for rec in self:
            if not rec.vehicle_id:
                rec.primary_meter_id = False
                rec.primary_meter_type = ''
                rec.primary_meter_uom = ''
                rec.primary_meter_api_driven = False
                continue

            meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', rec.vehicle_id.id),
                ('is_primary', '=', True),
            ], limit=1)

            if not meter:
                # Fallback: first meter on the vehicle
                meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', rec.vehicle_id.id),
                ], limit=1)

            rec.primary_meter_id = meter
            rec.primary_meter_type = (
                meter.odometer_type_id.name if meter else ''
            )
            rec.primary_meter_uom = (
                meter.uom if meter else ''
            )
            rec.primary_meter_api_driven = (
                meter.is_api_driven if meter else False
            )

    @api.depends('line_ids.subtotal', 'line_ids.qty')
    def _compute_total_cost(self):
        for rec in self:
            rec.total_material_cost = sum(rec.line_ids.mapped('subtotal'))
            rec.total_qty = sum(rec.line_ids.mapped('qty'))

    # ─────────────────────────────────────────────
    # ONCHANGE — auto-fill starting odometer
    # ─────────────────────────────────────────────

    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        """
        When a vehicle is selected:
        - Find the primary fleet.asset.odometer meter
        - Pre-fill starting_odometer from its current_value
        - If no asset odometer exists, fall back to vehicle.odometer
        """
        if not self.vehicle_id:
            self.starting_odometer = 0.0
            return

        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)

        if meter:
            self.starting_odometer = meter.current_value
        else:
            self.starting_odometer = self.vehicle_id.odometer or 0.0

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('end_date', 'start_date')
    def _check_dates(self):
        for rec in self:
            if rec.end_date and rec.start_date:
                if rec.end_date < rec.start_date:
                    raise ValidationError(
                        _('End date cannot be before start date.')
                    )

    @api.constrains('ending_odometer', 'starting_odometer')
    def _check_odometers(self):
        for rec in self:
            if rec.ending_odometer and rec.starting_odometer:
                if rec.ending_odometer < rec.starting_odometer:
                    raise ValidationError(
                        _('Ending odometer (%s) cannot be less than '
                          'starting odometer (%s).')
                        % (rec.ending_odometer, rec.starting_odometer)
                    )

    # ─────────────────────────────────────────────
    # WORKFLOW
    # ─────────────────────────────────────────────

    def action_start(self):
        for rec in self:
            # Auto-fill starting odometer from primary meter on start
            if not rec.starting_odometer and rec.vehicle_id:
                meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', rec.vehicle_id.id),
                    ('is_primary', '=', True),
                ], limit=1)
                rec.starting_odometer = (
                    meter.current_value if meter
                    else rec.vehicle_id.odometer or 0.0
                )
            rec.write({
                'state': 'in_progress',
                'start_date': fields.Datetime.now(),
            })

    def action_complete(self):
        """
        Complete the work order.
        If ending_odometer is provided, write it back to
        fleet.asset.odometer:
          - API-driven meters: uses sudo() to bypass the Admin restriction
            (workshop user cannot normally edit API meters)
          - Manual meters: writes directly

        Rule same as log sheet:
          Only update if this WO's date >= vehicle's last odometer date.
        """
        for rec in self:
            if not rec.line_ids:
                raise ValidationError(
                    _('Add materials before completing the work order.')
                )

            rec.write({
                'state': 'done',
                'end_date': fields.Datetime.now(),
            })

            # Odometer writeback
            if rec.ending_odometer and rec.vehicle_id:
                rec._write_back_odometer()

    def action_cancel(self):
        for rec in self:
            rec.state = 'cancel'

    # ─────────────────────────────────────────────
    # ODOMETER WRITEBACK
    # ─────────────────────────────────────────────

    def _write_back_odometer(self):
        """
        Write ending_odometer back to fleet.asset.odometer
        and vehicle.odometer / vehicle.odometer_date.

        Rules:
          1. Only update if ending_odometer > current meter value
             (never go backwards)
          2. API-driven meters: use sudo() — workshop user is allowed
             to correct meter values during work order completion
          3. After write, also update vehicle.odometer + odometer_date
             if this date is >= vehicle.odometer_date (same rule as log sheet)
        """
        self.ensure_one()

        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)

        today = fields.Date.today()
        vehicle = self.vehicle_id

        if meter:
            # Only update if ending > current (no backward movement)
            if self.ending_odometer > meter.current_value:
                meter.sudo().write({
                    'current_value': self.ending_odometer,
                    'last_updated': fields.Datetime.now(),
                })
                self.odometer_updated = True
                self.message_post(
                    body=_(
                        'Ending odometer %(ending)s %(uom)s written to '
                        'Asset Odometer [%(meter)s]. '
                        'Previous value: %(prev)s %(uom)s.'
                    ) % {
                        'ending': self.ending_odometer,
                        'uom': meter.uom or '',
                        'meter': meter.odometer_type_id.name or 'Primary Meter',
                        'prev': meter.current_value,
                    }
                )
            else:
                self.message_post(
                    body=_(
                        'Ending odometer (%s) not written back — '
                        'value is not greater than current meter (%s).'
                    ) % (self.ending_odometer, meter.current_value)
                )
        else:
            # No asset odometer meter — just update vehicle.odometer
            if (self.ending_odometer > (vehicle.odometer or 0)
                    and (not vehicle.odometer_date
                         or today >= vehicle.odometer_date)):
                vehicle.sudo().write({
                    'odometer': self.ending_odometer,
                    'odometer_date': today,
                })
                self.odometer_updated = True

        # Update vehicle.odometer + date if date qualifies
        if (self.odometer_updated
                and (not vehicle.odometer_date
                     or today >= vehicle.odometer_date)):
            vehicle.sudo().write({
                'odometer': self.ending_odometer,
                'odometer_date': today,
            })
