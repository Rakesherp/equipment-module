# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class FleetFuelLog(models.Model):
    _name = 'fleet.fuel.log'
    _description = 'Fleet Fuel Log'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', compute='_compute_name', store=True)

    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='Vehicle', required=True,
        ondelete='cascade', tracking=True,
    )
    driver_id = fields.Many2one('fleet.driver', string='Driver', tracking=True)

    # Rental link
    rental_contract_id = fields.Many2one(
        'fleet.rental.contract', string='Rental Contract', ondelete='set null', tracking=True,
    )

    # Project / accounting dimensions (auto-filled from vehicle)
    project_id = fields.Many2one(
        'project.project', string='Project', tracking=True,
        help='Project the vehicle was deployed on. Used on journal Dr line (Fuel Expense).',
    )
    ref_project_id = fields.Many2one(
        'project.project', string='Ref Project',
        compute='_compute_ref_project', store=True,
        help='Asset P&L dimension. Auto-filled from Project.',
    )

    date = fields.Date(required=True, default=fields.Date.today, tracking=True)
    quantity = fields.Float(string='Quantity (L)', required=True, digits=(10, 2), tracking=True)
    price_per_unit = fields.Monetary(string='Price per Liter', currency_field='currency_id')
    total_cost = fields.Monetary(required=True, currency_field='currency_id', tracking=True)

    odometer = fields.Float(string='Odometer (km)', required=True, tracking=True)
    odometer_difference = fields.Float(
        string='Distance Since Last Fill (km)', compute='_compute_odometer_difference', store=True,
    )
    fuel_efficiency = fields.Float(
        string='Fuel Efficiency (km/L)', compute='_compute_fuel_efficiency', store=True, digits=(10, 2),
    )

    fuel_station = fields.Char()
    fuel_station_location = fields.Char()
    invoice_reference = fields.Char()

    fuel_type_id = fields.Many2one(
        'fleet.fuel.type', related='vehicle_id.fuel_type_id', store=True, readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id, required=True,
    )
    company_id = fields.Many2one(
        'res.company', related='vehicle_id.company_id', store=True, readonly=True,
    )
    notes = fields.Text()

    # ── Accounting ───────────────────────────────────────────────────────────
    move_id = fields.Many2one(
        'account.move', string='Journal Entry', readonly=True, copy=False,
    )
    journal_posted = fields.Boolean(
        string='Journal Posted', compute='_compute_journal_posted', store=True,
    )

    _sql_constraints = [
        ('quantity_positive', 'CHECK(quantity > 0)', 'Fuel quantity must be positive!'),
        ('total_cost_positive', 'CHECK(total_cost >= 0)', 'Total cost must be positive!'),
        ('odometer_positive', 'CHECK(odometer >= 0)', 'Odometer must be positive!'),
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('vehicle_id', 'date', 'quantity')
    def _compute_name(self):
        for log in self:
            if log.vehicle_id and log.date:
                log.name = f"{log.vehicle_id.license_plate} - {log.date} - {log.quantity}L"
            else:
                log.name = 'New Fuel Log'

    @api.depends('project_id')
    def _compute_ref_project(self):
        for rec in self:
            rec.ref_project_id = rec.project_id

    @api.depends('move_id', 'move_id.state')
    def _compute_journal_posted(self):
        for rec in self:
            rec.journal_posted = bool(rec.move_id and rec.move_id.state == 'posted')

    @api.depends('odometer')
    def _compute_odometer_difference(self):
        for log in self:
            previous = self.search([
                ('vehicle_id', '=', log.vehicle_id.id),
                ('date', '<', log.date),
                ('id', '!=', log.id),
            ], limit=1, order='date desc')
            log.odometer_difference = log.odometer - previous.odometer if previous else 0.0

    @api.depends('odometer_difference', 'quantity')
    def _compute_fuel_efficiency(self):
        for log in self:
            log.fuel_efficiency = (
                log.odometer_difference / log.quantity
                if log.quantity > 0 and log.odometer_difference > 0 else 0.0
            )

    # ─────────────────────────────────────────────
    # ONCHANGE
    # ─────────────────────────────────────────────

    @api.onchange('quantity', 'price_per_unit')
    def _onchange_quantity_price(self):
        if self.quantity and self.price_per_unit:
            self.total_cost = self.quantity * self.price_per_unit

    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        if self.vehicle_id:
            self.odometer = self.vehicle_id.odometer
            if self.vehicle_id.current_driver_id:
                self.driver_id = self.vehicle_id.current_driver_id
            if self.vehicle_id.project_id:
                self.project_id = self.vehicle_id.project_id

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('odometer', 'vehicle_id')
    def _check_odometer(self):
        for log in self:
            if log.vehicle_id and log.odometer:
                if log.vehicle_id.odometer and log.odometer < log.vehicle_id.odometer:
                    if log.date >= fields.Date.today():
                        raise ValidationError(_(
                            'Odometer (%s km) cannot be less than vehicle odometer (%s km)'
                        ) % (log.odometer, log.vehicle_id.odometer))

    # ─────────────────────────────────────────────
    # CRUD
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        logs = super().create(vals_list)
        for log in logs:
            if log.vehicle_id:
                if not log.vehicle_id.odometer_date or log.date >= log.vehicle_id.odometer_date:
                    log.vehicle_id.write({'odometer': log.odometer, 'odometer_date': log.date})
                log.vehicle_id._compute_current_fuel_level()
        return logs

    def write(self, vals):
        result = super().write(vals)
        if 'odometer' in vals or 'date' in vals or 'quantity' in vals:
            for log in self:
                if log.vehicle_id:
                    if not log.vehicle_id.odometer_date or log.date >= log.vehicle_id.odometer_date:
                        log.vehicle_id.write({'odometer': log.odometer, 'odometer_date': log.date})
                    log.vehicle_id._compute_current_fuel_level()
        return result

    def unlink(self):
        vehicles = self.mapped('vehicle_id')
        result = super().unlink()
        for v in vehicles:
            v._compute_current_fuel_level()
        return result

    # ─────────────────────────────────────────────
    # JOURNAL POSTING — Fuel Expense
    # ─────────────────────────────────────────────

    def action_post_fuel_journal(self):
        """
        Post fuel expense journal entry.

        ┌────────────────────────────────────────────────────────────────────┐
        │ S.No │ Account        │ Dimension            │ Debit │ Credit      │
        │  1   │ Fuel Expense   │ Asset + Ref Project  │  X    │             │
        │  2   │ AP / Cash      │ -                    │       │  X          │
        └────────────────────────────────────────────────────────────────────┘

        Fuel is an Asset cost → uses Ref Project dimension so it does NOT
        hit the standard Project P&L.
        """
        for rec in self:
            if rec.move_id:
                raise ValidationError(
                    _('Journal entry %s already exists.') % rec.move_id.name
                )
            if not rec.total_cost or rec.total_cost <= 0:
                raise ValidationError(_('Total fuel cost must be greater than zero.'))

            params = self.env['ir.config_parameter'].sudo()
            expense_id = int(params.get_param('fleet.fuel_expense_account_id', 0))
            payable_id = int(params.get_param('fleet.fuel_payable_account_id', 0))
            journal_id = int(params.get_param('fleet.fuel_journal_id', 0))

            if not expense_id:
                raise ValidationError(_('Configure Fuel Expense Account in Fleet → Configuration → Settings.'))
            if not payable_id:
                raise ValidationError(_('Configure Fuel Payable/Cash Account in Fleet → Configuration → Settings.'))
            if not journal_id:
                raise ValidationError(_('Configure Fuel Journal in Fleet → Configuration → Settings.'))

            expense_acct = self.env['account.account'].browse(expense_id)
            payable_acct = self.env['account.account'].browse(payable_id)
            journal = self.env['account.journal'].browse(journal_id)

            ref_analytic = rec.ref_project_id.account_id if rec.ref_project_id else False
            dist = {str(ref_analytic.id): 100} if ref_analytic else {}

            line_vals = [
                {
                    'account_id': expense_acct.id,
                    'name': _('Fuel Expense: %s / %s') % (
                        rec.vehicle_id.name, rec.ref_project_id.name if rec.ref_project_id else '-',
                    ),
                    'debit': rec.total_cost,
                    'credit': 0.0,
                    'analytic_distribution': dist,
                    'fleet_vehicle_id': rec.vehicle_id.id,
                    'fleet_ref_project_id': rec.ref_project_id.id if rec.ref_project_id else False,
                },
                {
                    'account_id': payable_acct.id,
                    'name': _('Fuel Payable: %s') % rec.name,
                    'debit': 0.0,
                    'credit': rec.total_cost,
                },
            ]

            move = self.env['account.move'].create({
                'journal_id': journal.id,
                'date': rec.date,
                'ref': _('Fuel Expense – %s') % rec.name,
                'move_type': 'entry',
                'line_ids': [(0, 0, v) for v in line_vals],
            })
            move.action_post()
            rec.move_id = move.id
            rec.message_post(body=_('Fuel expense journal posted: %s') % move.name)

    def action_reverse_fuel_journal(self):
        self.ensure_one()
        if not self.move_id:
            raise ValidationError(_('No journal entry to reverse.'))
        reversal = self.move_id._reverse_moves(
            default_values_list=[{'date': fields.Date.today(), 'ref': _('Reversal of %s') % self.move_id.name}]
        )
        reversal.action_post()
        self.move_id = False
