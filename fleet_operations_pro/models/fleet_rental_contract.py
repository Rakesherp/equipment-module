# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import timedelta


class FleetRentalContract(models.Model):
    _name = 'fleet.rental.contract'
    _description = 'Fleet Rental Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc, id desc'
    _rec_name = 'name'

    # ─────────────────────────────────────────────
    # BASIC
    # ─────────────────────────────────────────────
    name = fields.Char(
        string='Contract Number', required=True, copy=False,
        readonly=True, default=lambda self: _('New'),
    )

    # ─────────────────────────────────────────────
    # CUSTOMER
    # ─────────────────────────────────────────────
    customer_id = fields.Many2one(
        'res.partner', string='Customer', required=True, tracking=True,
        domain=[('type', 'in', ['contact', 'invoice'])],
    )
    customer_phone = fields.Char(related='customer_id.phone', readonly=True)
    customer_email = fields.Char(related='customer_id.email', readonly=True)

    # ─────────────────────────────────────────────
    # VEHICLE
    # ─────────────────────────────────────────────
    vehicle_ids = fields.Many2many(
        'fleet.vehicle', 'fleet_rental_vehicle_rel', 'rental_id', 'vehicle_id',
        string='Vehicles', required=True, tracking=True,
    )
    vehicle_count = fields.Integer(compute='_compute_vehicle_count', store=True)
    driver_id = fields.Many2one('fleet.driver', string='Driver', tracking=True)

    # ─────────────────────────────────────────────
    # PROJECT / ACCOUNTING DIMENSIONS
    # ─────────────────────────────────────────────
    project_id = fields.Many2one(
        'project.project', string='Project', tracking=True,
        help='Project the asset is deployed on. Used as Dr-side analytic dimension.',
    )
    ref_project_id = fields.Many2one(
        'project.project', string='Ref Project', tracking=True,
        help='Asset P&L dimension. Used on Cr line so income appears in Asset P&L '
             'without affecting the real Project P&L. Defaults to Project if not set.',
    )

    # ─────────────────────────────────────────────
    # DATES
    # ─────────────────────────────────────────────
    start_date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    end_date = fields.Date(required=True, tracking=True)
    duration_days = fields.Integer(compute='_compute_duration', store=True)
    actual_return_date = fields.Date(tracking=True)

    # ─────────────────────────────────────────────
    # PRICING
    # ─────────────────────────────────────────────
    rental_rate_type = fields.Selection([
        ('daily', 'Daily'), ('weekly', 'Weekly'), ('monthly', 'Monthly'),
    ], default='daily', required=True, tracking=True)
    rental_rate = fields.Monetary(required=True, currency_field='currency_id', tracking=True)
    total_rental_amount = fields.Monetary(
        compute='_compute_total_rental_amount', store=True, currency_field='currency_id',
    )
    allowed_kilometers = fields.Float(string='Allowed Kilometers')
    extra_km_rate = fields.Monetary(currency_field='currency_id')
    distance_charges = fields.Monetary(
        compute='_compute_distance_charges', store=True, currency_field='currency_id',
    )
    additional_charges = fields.Monetary(currency_field='currency_id', tracking=True)
    discount = fields.Monetary(currency_field='currency_id', tracking=True)
    total_amount = fields.Monetary(
        compute='_compute_total_amount', store=True, currency_field='currency_id',
    )

    # ─────────────────────────────────────────────
    # DEPOSIT
    # ─────────────────────────────────────────────
    deposit_amount = fields.Monetary(currency_field='currency_id', tracking=True)
    deposit_returned = fields.Boolean(default=False, tracking=True)
    deposit_return_date = fields.Date(tracking=True)
    deposit_return_amount = fields.Monetary(currency_field='currency_id')

    # ─────────────────────────────────────────────
    # LOCATIONS & ODOMETER
    # ─────────────────────────────────────────────
    pickup_location = fields.Char()
    return_location = fields.Char()
    initial_odometer = fields.Float()
    final_odometer = fields.Float()
    distance_traveled = fields.Float(compute='_compute_distance_traveled', store=True)

    # ─────────────────────────────────────────────
    # FUEL
    # ─────────────────────────────────────────────
    fuel_log_ids = fields.One2many('fleet.fuel.log', 'rental_contract_id', string='Fuel Logs')
    fuel_log_count = fields.Integer(compute='_compute_fuel_log_count')
    initial_fuel_level = fields.Float(string='Initial Fuel Level (L)')
    final_fuel_level = fields.Float(string='Final Fuel Level (L)')
    initial_fuel_percentage = fields.Float(compute='_compute_initial_fuel_percentage')
    final_fuel_percentage = fields.Float(compute='_compute_final_fuel_percentage')
    fuel_recharge_policy = fields.Selection([
        ('none', 'No Recharge Required'),
        ('full', 'Full Tank'),
        ('percentage', 'Same Percentage as Start'),
    ], default='full', required=True)
    fuel_consumed = fields.Float(compute='_compute_fuel_consumed')
    fuel_cost_to_charge = fields.Monetary(
        compute='_compute_fuel_cost_to_charge', currency_field='currency_id',
    )

    # ─────────────────────────────────────────────
    # TOLL
    # ─────────────────────────────────────────────
    toll_record_ids = fields.One2many('fleet.toll.record', 'rental_contract_id', string='Toll Records')
    toll_count = fields.Integer(compute='_compute_toll_count')
    total_toll_cost = fields.Monetary(compute='_compute_total_toll_cost', currency_field='currency_id')

    # ─────────────────────────────────────────────
    # TRIPS
    # ─────────────────────────────────────────────
    trip_ids = fields.One2many('fleet.trip', 'rental_contract_id', string='Trips')
    trip_count = fields.Integer(compute='_compute_trip_count')
    total_trip_distance = fields.Float(compute='_compute_total_trip_distance')

    # ─────────────────────────────────────────────
    # ACCOUNTING
    # ─────────────────────────────────────────────
    rental_move_id = fields.Many2one(
        'account.move', string='Rental Journal Entry', readonly=True, copy=False,
    )
    rental_journal_posted = fields.Boolean(
        string='Journal Posted', compute='_compute_rental_journal_posted', store=True,
    )

    # ─────────────────────────────────────────────
    # STATE
    # ─────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'), ('confirmed', 'Confirmed'), ('active', 'Active'),
        ('completed', 'Completed'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, readonly=True)

    notes = fields.Text()
    terms_conditions = fields.Text(string='Terms & Conditions')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', readonly=True)
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('check_dates', 'CHECK(end_date >= start_date)', 'End date must be after start date!'),
        ('check_deposit', 'CHECK(deposit_amount >= 0)', 'Deposit amount must be positive!'),
        ('check_rental_rate', 'CHECK(rental_rate >= 0)', 'Rental rate must be positive!'),
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('vehicle_ids')
    def _compute_vehicle_count(self):
        for r in self:
            r.vehicle_count = len(r.vehicle_ids)

    @api.depends('start_date', 'end_date')
    def _compute_duration(self):
        for r in self:
            r.duration_days = (r.end_date - r.start_date).days + 1 if r.start_date and r.end_date else 0

    @api.depends('rental_rate', 'rental_rate_type', 'duration_days', 'vehicle_count')
    def _compute_total_rental_amount(self):
        for r in self:
            if r.rental_rate_type == 'daily':
                r.total_rental_amount = r.rental_rate * r.duration_days * r.vehicle_count
            elif r.rental_rate_type == 'weekly':
                r.total_rental_amount = r.rental_rate * (r.duration_days / 7.0) * r.vehicle_count
            elif r.rental_rate_type == 'monthly':
                r.total_rental_amount = r.rental_rate * (r.duration_days / 30.0) * r.vehicle_count
            else:
                r.total_rental_amount = 0.0

    @api.depends('initial_odometer', 'final_odometer')
    def _compute_distance_traveled(self):
        for r in self:
            r.distance_traveled = (
                r.final_odometer - r.initial_odometer
                if r.final_odometer and r.initial_odometer else 0.0
            )

    @api.depends('fuel_log_ids')
    def _compute_fuel_log_count(self):
        for r in self:
            r.fuel_log_count = len(r.fuel_log_ids)

    @api.depends('initial_fuel_level', 'vehicle_ids', 'vehicle_ids.fuel_tank_capacity')
    def _compute_initial_fuel_percentage(self):
        for r in self:
            v = r.vehicle_ids[0] if r.vehicle_ids else False
            r.initial_fuel_percentage = (
                (r.initial_fuel_level / v.fuel_tank_capacity) * 100
                if r.initial_fuel_level and v and v.fuel_tank_capacity > 0 else 0.0
            )

    @api.depends('final_fuel_level', 'vehicle_ids', 'vehicle_ids.fuel_tank_capacity')
    def _compute_final_fuel_percentage(self):
        for r in self:
            v = r.vehicle_ids[0] if r.vehicle_ids else False
            r.final_fuel_percentage = (
                (r.final_fuel_level / v.fuel_tank_capacity) * 100
                if r.final_fuel_level and v and v.fuel_tank_capacity > 0 else 0.0
            )

    @api.depends('fuel_log_ids.quantity')
    def _compute_fuel_consumed(self):
        for r in self:
            r.fuel_consumed = sum(r.fuel_log_ids.mapped('quantity'))

    @api.depends('initial_fuel_level', 'final_fuel_level', 'fuel_recharge_policy',
                 'fuel_log_ids.total_cost', 'vehicle_ids.fuel_tank_capacity')
    def _compute_fuel_cost_to_charge(self):
        for r in self:
            cost = 0.0
            if not r.vehicle_ids:
                r.fuel_cost_to_charge = 0.0
                continue
            v = r.vehicle_ids[0]
            avg = r._get_average_fuel_price() or 1.5
            if r.fuel_recharge_policy == 'full' and r.final_fuel_level and v.fuel_tank_capacity > 0:
                shortage = v.fuel_tank_capacity - r.final_fuel_level
                cost = shortage * avg if shortage > 0 else 0.0
            elif r.fuel_recharge_policy == 'percentage' and r.initial_fuel_level and r.final_fuel_level:
                diff = r.initial_fuel_level - r.final_fuel_level
                cost = diff * avg if diff > 0 else 0.0
            r.fuel_cost_to_charge = cost

    @api.depends('toll_record_ids')
    def _compute_toll_count(self):
        for r in self:
            r.toll_count = len(r.toll_record_ids)

    @api.depends('toll_record_ids.amount')
    def _compute_total_toll_cost(self):
        for r in self:
            r.total_toll_cost = sum(r.toll_record_ids.mapped('amount'))

    @api.depends('trip_ids')
    def _compute_trip_count(self):
        for r in self:
            r.trip_count = len(r.trip_ids)

    @api.depends('trip_ids.distance')
    def _compute_total_trip_distance(self):
        for r in self:
            r.total_trip_distance = sum(r.trip_ids.mapped('distance'))

    @api.depends('distance_traveled', 'allowed_kilometers', 'extra_km_rate')
    def _compute_distance_charges(self):
        for r in self:
            if r.distance_traveled and r.allowed_kilometers and r.extra_km_rate:
                excess = r.distance_traveled - r.allowed_kilometers
                r.distance_charges = excess * r.extra_km_rate if excess > 0 else 0.0
            else:
                r.distance_charges = 0.0

    @api.depends('total_rental_amount', 'distance_charges', 'fuel_cost_to_charge',
                 'total_toll_cost', 'additional_charges', 'discount')
    def _compute_total_amount(self):
        for r in self:
            r.total_amount = max(0.0, (
                r.total_rental_amount + r.distance_charges + r.fuel_cost_to_charge
                + r.total_toll_cost + r.additional_charges - r.discount
            ))

    @api.depends('rental_move_id', 'rental_move_id.state')
    def _compute_rental_journal_posted(self):
        for r in self:
            r.rental_journal_posted = bool(r.rental_move_id and r.rental_move_id.state == 'posted')

    # ─────────────────────────────────────────────
    # HELPERS
    # ─────────────────────────────────────────────

    def _get_average_fuel_price(self):
        self.ensure_one()
        qty = sum(self.fuel_log_ids.mapped('quantity'))
        cost = sum(self.fuel_log_ids.mapped('total_cost'))
        return cost / qty if qty > 0 else 0.0

    def _fleet_param(self, key):
        try:
            return int(self.env['ir.config_parameter'].sudo().get_param(key, 0))
        except (TypeError, ValueError):
            return 0

    def _require_account(self, param_key, label):
        aid = self._fleet_param(param_key)
        if not aid:
            raise ValidationError(
                _('Please configure "%s" in Fleet → Configuration → Settings.') % label
            )
        return self.env['account.account'].browse(aid)

    def _require_journal(self, param_key, label):
        jid = self._fleet_param(param_key)
        if not jid:
            raise ValidationError(
                _('Please configure "%s" journal in Fleet → Configuration → Settings.') % label
            )
        return self.env['account.journal'].browse(jid)

    @staticmethod
    def _analytic_dist(analytic_account):
        return {str(analytic_account.id): 100} if analytic_account and analytic_account.id else {}

    # ─────────────────────────────────────────────
    # CRUD
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('fleet.rental.contract') or _('New')
        return super().create(vals_list)

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('start_date', 'end_date')
    def _check_dates(self):
        for r in self:
            if r.start_date and r.end_date and r.end_date < r.start_date:
                raise ValidationError(_('End date cannot be before start date!'))

    @api.constrains('initial_odometer', 'final_odometer')
    def _check_odometer(self):
        for r in self:
            if r.final_odometer and r.initial_odometer and r.final_odometer < r.initial_odometer:
                raise ValidationError(_('Final odometer cannot be less than initial odometer!'))

    @api.constrains('deposit_return_amount', 'deposit_amount')
    def _check_deposit_return(self):
        for r in self:
            if r.deposit_return_amount and r.deposit_amount:
                if r.deposit_return_amount > r.deposit_amount:
                    raise ValidationError(_('Deposit return amount cannot exceed deposit amount!'))

    # ─────────────────────────────────────────────
    # WORKFLOW
    # ─────────────────────────────────────────────

    def action_confirm(self):
        for r in self:
            if r.state != 'draft':
                raise ValidationError(_('Only draft contracts can be confirmed!'))
            if not r.vehicle_ids:
                raise ValidationError(_('Please select at least one vehicle!'))
            if not r.customer_id:
                raise ValidationError(_('Customer is required!'))
            if not r.rental_rate or r.rental_rate <= 0:
                raise ValidationError(_('Rental rate must be greater than zero!'))
            r.write({'state': 'confirmed'})
            r.message_post(body=_('Rental contract confirmed.'))

    def action_start_rental(self):
        """
        FIXED: Uses check_availability() for all vehicles.
        Also updates both status_id and state fields on vehicle.
        """
        BLOCKED_STATES = ['rented', 'in_maintenance', 'out_of_service', 'sold', 'disposed']
        for r in self:
            if r.state != 'confirmed':
                raise ValidationError(_('Only confirmed contracts can be started!'))
            if not r.initial_odometer:
                raise ValidationError(_('Please record initial odometer reading!'))
            if not r.initial_fuel_level:
                raise ValidationError(_('Please record initial fuel level!'))

            for vehicle in r.vehicle_ids:
                if vehicle.state in BLOCKED_STATES:
                    raise ValidationError(
                        _('Vehicle %s is not available (state: %s).') % (vehicle.name, vehicle.state)
                    )
                is_available, blocker, blocker_type = vehicle.check_availability(r.start_date, r.end_date)
                if not is_available:
                    if blocker_type == 'rental':
                        raise ValidationError(
                            _('Vehicle %s is already on rental contract %s.') % (vehicle.name, blocker.name)
                        )
                    elif blocker_type == 'maintenance':
                        raise ValidationError(
                            _('Vehicle %s has scheduled maintenance on %s.') % (vehicle.name, blocker.date)
                        )

            r.write({'state': 'active'})
            rented_status = self.env['fleet.vehicle.status'].search([('code', '=', 'rented')], limit=1)
            if rented_status:
                r.vehicle_ids.write({'status_id': rented_status.id})
            r.vehicle_ids.write({'state': 'rented'})
            r.message_post(body=_('Rental started. Vehicle(s) marked as rented.'))

    def action_complete_rental(self):
        for r in self:
            if r.state != 'active':
                raise ValidationError(_('Only active rentals can be completed!'))
            if not r.final_odometer:
                raise ValidationError(_('Please record final odometer reading!'))
            if not r.final_fuel_level:
                raise ValidationError(_('Please record final fuel level!'))

            r.write({
                'state': 'completed',
                'actual_return_date': fields.Date.context_today(self),
            })
            available_status = self.env['fleet.vehicle.status'].search([('code', '=', 'available')], limit=1)
            if available_status:
                r.vehicle_ids.write({'status_id': available_status.id})
            r.vehicle_ids.write({'state': 'available'})
            r.message_post(body=_('Rental completed. Vehicle(s) marked as available.'))

            # Auto-post journal if accounts are configured
            if r.project_id and r._fleet_param('fleet.rental_income_account_id'):
                try:
                    r.action_post_rental_journal()
                except ValidationError as e:
                    r.message_post(body=_('⚠️ Journal auto-post skipped: %s') % str(e))

    def action_cancel(self):
        for r in self:
            if r.state not in ['draft', 'confirmed', 'active']:
                raise ValidationError(_('Cannot cancel a %s contract!') % r.state)
            if r.state == 'active':
                available_status = self.env['fleet.vehicle.status'].search([('code', '=', 'available')], limit=1)
                if available_status:
                    r.vehicle_ids.write({'status_id': available_status.id})
                r.vehicle_ids.write({'state': 'available'})
            r.write({'state': 'cancelled'})
            r.message_post(body=_('Rental contract cancelled.'))

    def action_return_deposit(self):
        for r in self:
            if not r.deposit_returned:
                r.deposit_returned = True
                r.deposit_return_date = fields.Date.context_today(self)
                if not r.deposit_return_amount:
                    r.deposit_return_amount = r.deposit_amount
                r.message_post(body=_('Deposit returned: %s') % r.deposit_return_amount)

    # ─────────────────────────────────────────────
    # JOURNAL POSTING
    # ─────────────────────────────────────────────

    def action_post_rental_journal(self):
        """
        Posts the Rental Income / Receivable journal entry.

        ┌────────────────────────────────────────────────────────────────────┐
        │ S.No │ Account             │ Dimension              │ Dr/Cr        │
        │  1   │ Rental Receivable   │ Asset + Project        │ Debit        │
        │  2   │ Rental Income       │ Asset + Ref Project    │ Credit       │
        └────────────────────────────────────────────────────────────────────┘

        Multi-vehicle: each vehicle gets its own Dr/Cr pair split equally.
        Ref Project on the Cr line keeps income inside Asset P&L without
        affecting the real Project P&L.
        """
        for rec in self:
            if rec.rental_move_id:
                raise ValidationError(
                    _('Journal entry %s already exists. Reverse it before re-posting.')
                    % rec.rental_move_id.name
                )
            if not rec.total_amount or rec.total_amount <= 0:
                raise ValidationError(_('Total amount must be greater than zero.'))
            if not rec.project_id:
                raise ValidationError(_('Please select a Project before posting.'))

            receivable_acct = rec._require_account(
                'fleet.rental_receivable_account_id', 'Rental Receivable Account'
            )
            income_acct = rec._require_account(
                'fleet.rental_income_account_id', 'Rental Income Account'
            )
            journal = rec._require_journal('fleet.rental_journal_id', 'Asset Rent Journal')

            project_analytic = rec.project_id.account_id if rec.project_id else False
            ref_proj = rec.ref_project_id or rec.project_id
            ref_project_analytic = ref_proj.account_id if ref_proj else False

            vehicle_count = len(rec.vehicle_ids) or 1
            per_vehicle_amount = rec.total_amount / vehicle_count

            line_vals = []
            for vehicle in rec.vehicle_ids:
                # Dr — Rental Receivable (Project dimension)
                line_vals.append({
                    'account_id': receivable_acct.id,
                    'name': _('Rental Receivable: %s / %s') % (vehicle.name, rec.project_id.name),
                    'debit': per_vehicle_amount,
                    'credit': 0.0,
                    'analytic_distribution': rec._analytic_dist(project_analytic),
                    'fleet_vehicle_id': vehicle.id,
                    'fleet_project_id': rec.project_id.id,
                })
                # Cr — Rental Income (Ref Project dimension)
                line_vals.append({
                    'account_id': income_acct.id,
                    'name': _('Rental Income: %s / %s') % (vehicle.name, rec.project_id.name),
                    'debit': 0.0,
                    'credit': per_vehicle_amount,
                    'analytic_distribution': rec._analytic_dist(ref_project_analytic),
                    'fleet_vehicle_id': vehicle.id,
                    'fleet_ref_project_id': ref_proj.id if ref_proj else False,
                })

            move = self.env['account.move'].create({
                'journal_id': journal.id,
                'date': rec.actual_return_date or rec.end_date,
                'ref': _('Rental Income – %s') % rec.name,
                'move_type': 'entry',
                'line_ids': [(0, 0, v) for v in line_vals],
            })
            move.action_post()
            rec.rental_move_id = move.id
            rec.message_post(body=_('Rental journal entry posted: %s') % move.name)

    def action_reverse_rental_journal(self):
        self.ensure_one()
        if not self.rental_move_id:
            raise ValidationError(_('No journal entry to reverse.'))
        reversal = self.rental_move_id._reverse_moves(
            default_values_list=[{
                'date': fields.Date.today(),
                'ref': _('Reversal of %s') % self.rental_move_id.name,
            }]
        )
        reversal.action_post()
        self.rental_move_id = False
        self.message_post(body=_('Rental journal entry reversed.'))