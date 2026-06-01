# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class FleetLogSheet(models.Model):
    _name = "fleet.log.sheet"
    _description = "Fleet Daily Log Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # ─────────────────────────────────────────────
    # BASIC INFO
    # ─────────────────────────────────────────────
    name = fields.Char(
        string='Reference',
        compute='_compute_log_name',
        store=True,
    )
    date = fields.Date(
        string='Date',
        required=True,
        default=fields.Date.today,
        tracking=True,
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        ondelete='cascade',
        tracking=True,
    )
    driver_id = fields.Many2one('fleet.driver', string='Driver', tracking=True)
    project_id = fields.Many2one(
        'project.project',
        string='Project',
        tracking=True,
    )
    ref_project_id = fields.Many2one(
        'project.project',
        string='Ref Project',
        compute='_compute_ref_project',
        store=True,
    )
    operator_id = fields.Many2one('hr.employee', string='Operator')

    # ─────────────────────────────────────────────
    # ODOMETER
    # ─────────────────────────────────────────────
    opening_odometer = fields.Float(
        string='Opening Odometer', digits=(16, 2), tracking=True,
    )
    closing_odometer = fields.Float(
        string='Closing Odometer', digits=(16, 2), tracking=True,
    )
    distance_travelled = fields.Float(
        string='Distance Travelled (km)',
        compute='_compute_distance_travelled',
        store=True, digits=(16, 2),
    )

    # ─────────────────────────────────────────────
    # HOURS
    # ─────────────────────────────────────────────
    start_hour = fields.Float(string='Start Hour')
    end_hour = fields.Float(string='End Hour')
    running_hours = fields.Float(
        string='Running Hours',
        compute='_compute_hours',
        store=True,
    )
    downtime_hours = fields.Float(string='Downtime Hours')

    # ─────────────────────────────────────────────
    # FUEL
    # ─────────────────────────────────────────────
    fuel_issued = fields.Float(string='Fuel Issued (Litres)')
    fuel_efficiency = fields.Float(
        string='Fuel Efficiency',
        compute='_compute_efficiency',
        store=True, digits=(16, 4),
    )
    engine_run_time = fields.Float(
        string="Engine Run Hours"
    )  # 2:05:46 = 2.10 hrs

    initial_fuel = fields.Float(string="Initial Fuel (L)")
    filled = fields.Float(string="Filled Fuel (L)")
    fuel_consumed = fields.Float(string="Fuel Consumed (L)")
    final_fuel_level = fields.Float(string="Final Fuel (L)")

    mileage = fields.Float(string="Mileage KM/L")

    total_fillings = fields.Integer()
    total_thefts = fields.Integer()
    stolen_fuel = fields.Float(string="Stolen Fuel (L)")

    # ─────────────────────────────────────────────
    # PRODUCTIVITY
    # ─────────────────────────────────────────────
    productivity = fields.Float(string='Output / Productivity')
    remarks = fields.Text()

    # ─────────────────────────────────────────────
    # RENT
    # ROOT CAUSE FIX:
    #   rent_uom and unit_rent were defined as `related` fields pointing to
    #   rent_config_id (which is itself a computed+stored field).
    #   In Odoo 18, `related` fields on a computed Many2one do NOT
    #   automatically recompute after save — they resolve to False/0 in the DB.
    #
    #   FIX: Replace all `related` fields with proper `@api.depends` computes
    #   that explicitly depend on `rent_config_id` AND all its source triggers.
    #   This guarantees values are recomputed and stored correctly on save.
    # ─────────────────────────────────────────────
    rent_config_id = fields.Many2one(
        'fleet.rent.config',
        string='Rent Config',
        compute='_compute_rent_config',
        store=True,
    )

    # FIXED: was related='rent_config_id.rent_uom' → now proper compute
    rent_uom = fields.Selection([
        ('load', 'Load (m³ / Trip)'),
        ('day', 'Day'),
        ('km', 'Kilometer'),
        ('hr', 'Hour'),
    ], string='Rent UOM',
        compute='_compute_rent_fields',
        store=True,
    )

    # FIXED: was related='rent_config_id.unit_rent' → now proper compute
    unit_rent = fields.Monetary(
        string='Unit Rent',
        currency_field='currency_id',
        compute='_compute_rent_fields',
        store=True,
    )

    rent_qty = fields.Float(
        string='Rent Qty',
        compute='_compute_rent_qty',
        store=True, digits=(16, 2),
    )
    rent_amount = fields.Monetary(
        string='Rent Amount',
        compute='_compute_rent_amount',
        store=True,
        currency_field='currency_id',
    )
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id,
    )

    # ─────────────────────────────────────────────
    # ACCOUNTING
    # ─────────────────────────────────────────────
    move_id = fields.Many2one(
        'account.move', string='Journal Entry', readonly=True, copy=False,
    )
    journal_posted = fields.Boolean(
        string='Journal Posted',
        compute='_compute_journal_posted',
        store=True,
    )

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('done', 'Done'),
    ], default='draft', tracking=True)

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('vehicle_id', 'date')
    def _compute_log_name(self):
        for log in self:
            if log.vehicle_id and log.date:
                log.name = f"{log.vehicle_id.license_plate} - {log.date}"
            else:
                log.name = 'New Log Sheet'

    @api.depends('project_id')
    def _compute_ref_project(self):
        for rec in self:
            rec.ref_project_id = rec.project_id

    @api.depends('move_id', 'move_id.state')
    def _compute_journal_posted(self):
        for rec in self:
            rec.journal_posted = bool(rec.move_id and rec.move_id.state == 'posted')

    @api.depends('opening_odometer', 'closing_odometer')
    def _compute_distance_travelled(self):
        for rec in self:
            if rec.closing_odometer and rec.opening_odometer:
                rec.distance_travelled = max(
                    0.0, rec.closing_odometer - rec.opening_odometer
                )
            else:
                rec.distance_travelled = 0.0

    @api.depends('start_hour', 'end_hour')
    def _compute_hours(self):
        for rec in self:
            rec.running_hours = (
                rec.end_hour - rec.start_hour
                if rec.end_hour >= rec.start_hour else 0.0
            )

    @api.depends('running_hours', 'distance_travelled', 'fuel_issued')
    def _compute_efficiency(self):
        for rec in self:
            if not rec.fuel_issued:
                rec.fuel_efficiency = 0.0
            elif rec.distance_travelled:
                rec.fuel_efficiency = rec.distance_travelled / rec.fuel_issued
            elif rec.running_hours:
                rec.fuel_efficiency = rec.running_hours / rec.fuel_issued
            else:
                rec.fuel_efficiency = 0.0

    @api.depends('vehicle_id', 'project_id', 'date')
    def _compute_rent_config(self):
        """
        Picks the best matching fleet.rent.config for this
        vehicle + project + date combination.
        Stored so the value survives page reload.
        """
        for rec in self:
            if not rec.vehicle_id or not rec.date:
                rec.rent_config_id = False
                continue
            config = self.env['fleet.rent.config']._get_best_config(
                vehicle=rec.vehicle_id,
                project=rec.project_id,
                date=rec.date,
                company=self.env.company,
            )
            rec.rent_config_id = config or False

    @api.depends('rent_config_id', 'rent_config_id.rent_uom',
                 'rent_config_id.unit_rent')
    def _compute_rent_fields(self):
        """
        FIX: Explicitly computes rent_uom and unit_rent from rent_config_id.
        Using @api.depends with the sub-fields ensures Odoo recomputes and
        stores the values correctly every time rent_config_id changes —
        including after the record is saved and reloaded.

        Previously these were `related` fields which silently returned
        False/0 after save because Odoo does not chain-recompute
        `related` fields off a computed Many2one.
        """
        for rec in self:
            if rec.rent_config_id:
                rec.rent_uom = rec.rent_config_id.rent_uom
                rec.unit_rent = rec.rent_config_id.unit_rent
            else:
                rec.rent_uom = False
                rec.unit_rent = 0.0

    @api.depends('rent_config_id', 'rent_uom',
                 'distance_travelled', 'running_hours', 'productivity')
    def _compute_rent_qty(self):
        """
        Maps rent_uom → correct quantity field:
          km   → distance_travelled
          hr   → running_hours
          day  → 1.0 (one log sheet = one day)
          load → productivity
        """
        for rec in self:
            if not rec.rent_config_id:
                rec.rent_qty = 0.0
                continue
            uom = rec.rent_uom
            if uom == 'load':
                rec.rent_qty = rec.productivity
            elif uom == 'km':
                rec.rent_qty = rec.distance_travelled
            elif uom == 'hr':
                rec.rent_qty = rec.running_hours
            elif uom == 'day':
                rec.rent_qty = 1.0
            else:
                rec.rent_qty = 0.0

    @api.depends('unit_rent', 'rent_qty')
    def _compute_rent_amount(self):
        for rec in self:
            rec.rent_amount = (rec.unit_rent or 0.0) * (rec.rent_qty or 0.0)

    # ─────────────────────────────────────────────
    # ONCHANGE
    # ─────────────────────────────────────────────

    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        primary_meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)
        if self.vehicle_id:
            if self.vehicle_id.project_id:
                self.project_id = self.vehicle_id.project_id
            if self.vehicle_id.odometer:
                self.opening_odometer = primary_meter.current_value or self.vehicle_id.odometer or 0.00

    @api.onchange('date', 'vehicle_id')
    def _onchange_date_vehicle(self):
        if self.vehicle_id and not self.opening_odometer:
            self.opening_odometer = self.vehicle_id.odometer or 0.0

    # ─────────────────────────────────────────────
    # ODOMETER WRITEBACK
    # ─────────────────────────────────────────────

    def _should_update_asset_odometer(self):
        self.ensure_one()
        if not self.closing_odometer or not self.vehicle_id:
            return False
        vehicle = self.vehicle_id
        if not vehicle.odometer_date:
            return True
        return self.date >= vehicle.odometer_date

    def _update_asset_odometer(self):
        self.ensure_one()
        vehicle = self.vehicle_id

        vehicle.sudo().write({
            'odometer': self.closing_odometer,
            'odometer_date': self.date,
        })

        primary_meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', vehicle.id),
            ('is_primary', '=', True),
        ], limit=1)

        if primary_meter:
            primary_meter.action_update_from_log_sheet(
                self.closing_odometer,
                log_sheet_ref=self.name,
            )

    # ─────────────────────────────────────────────
    # WORKFLOW
    # ─────────────────────────────────────────────

    def action_confirm(self):
        for rec in self:
            rec.state = 'confirmed'

    def action_done(self):
        for rec in self:
            if rec._should_update_asset_odometer():
                rec._update_asset_odometer()
                rec.message_post(
                    body=_(
                        'Closing odometer %s written back to Asset Odometer '
                        '(log date %s ≥ asset odometer date %s).'
                    ) % (
                        rec.closing_odometer,
                        rec.date,
                        rec.vehicle_id.odometer_date,
                    )
                )
            else:
                rec.message_post(
                    body=_(
                        'Closing odometer NOT written back — '
                        'past-date entry (log date %s < asset odometer date %s).'
                    ) % (rec.date, rec.vehicle_id.odometer_date)
                )
            rec.state = 'done'

    def action_reset(self):
        for rec in self:
            if rec.move_id:
                raise ValidationError(
                    _('Cannot reset a log sheet with a posted journal entry. '
                      'Please reverse the journal entry first.')
                )
            rec.state = 'draft'

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('end_hour', 'start_hour')
    def _check_hours(self):
        for rec in self:
            if rec.end_hour and rec.start_hour:
                if rec.end_hour < rec.start_hour:
                    raise ValidationError(
                        _('End hour cannot be less than start hour.')
                    )

    @api.constrains('closing_odometer', 'opening_odometer')
    def _check_odometer(self):
        for rec in self:
            if rec.closing_odometer and rec.opening_odometer:
                if rec.closing_odometer < rec.opening_odometer:
                    raise ValidationError(
                        _('Closing odometer cannot be less than opening odometer.')
                    )

    # ─────────────────────────────────────────────
    # JOURNAL POSTING
    # ─────────────────────────────────────────────

    def action_post_log_sheet_journal(self):
        for rec in self:
            if rec.move_id:
                raise ValidationError(
                    _('Journal entry %s already exists. Reverse it before re-posting.')
                    % rec.move_id.name
                )
            if not rec.rent_amount or rec.rent_amount <= 0:
                raise ValidationError(
                    _('Rent Amount is zero. Ensure a valid Rent Config is '
                      'matched and Rent Qty is not zero.')
                )
            if not rec.project_id:
                raise ValidationError(
                    _('Please select a Project before posting.')
                )
            if not rec.rent_config_id:
                raise ValidationError(
                    _('No Rent Config matched for this vehicle/project/date. '
                      'Please create one in Fleet → Configuration → Rent Config.')
                )

            params = self.env['ir.config_parameter'].sudo()
            expense_id = int(params.get_param('fleet.rent_expense_account_id', 0))
            income_id = int(params.get_param('fleet.rent_income_account_id', 0))
            journal_id = int(params.get_param('fleet.rental_journal_id', 0))

            if not expense_id:
                raise ValidationError(
                    _('Configure Asset Rent Expense Account in Fleet → Configuration → Settings.')
                )
            if not income_id:
                raise ValidationError(
                    _('Configure Asset Rent Income Account in Fleet → Configuration → Settings.')
                )
            if not journal_id:
                raise ValidationError(
                    _('Configure Asset Rent Journal in Fleet → Configuration → Settings.')
                )

            expense_acct = self.env['account.account'].browse(expense_id)
            income_acct = self.env['account.account'].browse(income_id)
            journal = self.env['account.journal'].browse(journal_id)

            ref_analytic = (
                rec.ref_project_id.account_id if rec.ref_project_id else False
            )
            dist = {str(ref_analytic.id): 100} if ref_analytic else {}

            label = _('%(vehicle)s / %(project)s / %(date)s [%(uom)s x %(qty)s]') % {
                'vehicle': rec.vehicle_id.name,
                'project': rec.project_id.name if rec.project_id else '-',
                'date': rec.date,
                'uom': rec.rent_uom or '',
                'qty': rec.rent_qty,
            }

            line_vals = [
                # ── Line 1: DEBIT — Asset Rent Expense ──────────────────────
                # S.No | Account            | Asset | Ref Asset  | Project | Ref Project | Dr
                #   1  | Asset Rent Expense |       | TN59CM205  | Site A  |             | X
                #
                # fleet_vehicle_id     = blank  (no asset on expense Dr line)
                # fleet_ref_vehicle_id = vehicle (Ref Asset column)
                # fleet_project_id     = project (Project column)
                # fleet_ref_project_id = blank
                {
                    'account_id': expense_acct.id,
                    'name': _('Asset Rent Expense: %s') % label,
                    'debit': rec.rent_amount,
                    'credit': 0.0,
                    'analytic_distribution': dist,
                    # Debit/Expense line:
                    #   Asset      = blank
                    #   Ref Asset  = vehicle license plate
                    #   Project    = project
                    #   Ref Project= blank
                    'fleet_asset': '',
                    'fleet_ref_asset': rec.vehicle_id.license_plate or '',
                    'fleet_project_id': rec.project_id.id if rec.project_id else False,
                    'fleet_ref_project_id': False,
                },
                {
                    'account_id': income_acct.id,
                    'name': _('Asset Rent Income: %s') % label,
                    'debit': 0.0,
                    'credit': rec.rent_amount,
                    'analytic_distribution': dist,
                    # Credit/Income line:
                    #   Asset      = vehicle license plate
                    #   Ref Asset  = blank
                    #   Project    = blank
                    #   Ref Project= project
                    'fleet_asset': rec.vehicle_id.license_plate or '',
                    'fleet_ref_asset': '',
                    'fleet_project_id': False,
                    'fleet_ref_project_id': rec.ref_project_id.id if rec.ref_project_id else False,
                },
            ]

            move = self.env['account.move'].create({
                'journal_id': journal.id,
                'date': rec.date,
                'ref': _('Asset Rent – %s') % rec.name,
                'move_type': 'entry',
                'line_ids': [(0, 0, v) for v in line_vals],
            })
            move.action_post()
            rec.move_id = move.id
            rec.message_post(
                body=_('Asset Rent journal posted: %s | Amount: %s | Config: %s')
                     % (move.name, rec.rent_amount, rec.rent_config_id.display_name)
            )

    def action_reverse_log_sheet_journal(self):
        self.ensure_one()
        if not self.move_id:
            raise ValidationError(_('No journal entry to reverse.'))
        reversal = self.move_id._reverse_moves(
            default_values_list=[{
                'date': fields.Date.today(),
                'ref': _('Reversal of %s') % self.move_id.name,
            }]
        )
        reversal.action_post()
        self.move_id = False
        self.message_post(body=_('Log sheet journal entry reversed.'))