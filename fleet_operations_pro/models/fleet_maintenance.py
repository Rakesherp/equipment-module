# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class FleetMaintenance(models.Model):
    _name = 'fleet.maintenance'
    _description = 'Fleet Maintenance'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', compute='_compute_name', store=True)

    vehicle_id = fields.Many2one(
        'fleet.vehicle', string='Vehicle', required=True, ondelete='cascade', tracking=True,
    )
    maintenance_type_id = fields.Many2one(
        'fleet.maintenance.type', string='Maintenance Type', required=True, tracking=True,
    )
    schedule_id = fields.Many2one(
        'fleet.maintenance.schedule', string='Maintenance Schedule', ondelete='set null',
    )
    date = fields.Date(required=True, default=fields.Date.today, tracking=True)
    description = fields.Text(required=True)
    odometer = fields.Float(string='Odometer (km)', required=True, tracking=True)
    cost = fields.Monetary(required=True, currency_field='currency_id', tracking=True)
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id, required=True,
    )

    service_provider = fields.Char()
    service_provider_partner_id = fields.Many2one('res.partner', string='Service Provider Contact')
    service_location = fields.Char()
    invoice_reference = fields.Char()

    state = fields.Selection([
        ('scheduled', 'Scheduled'), ('in_progress', 'In Progress'),
        ('completed', 'Completed'), ('cancelled', 'Cancelled'),
    ], default='scheduled', required=True, tracking=True, readonly=True)

    completion_date = fields.Date()
    under_warranty = fields.Boolean(default=False)
    warranty_details = fields.Text()
    parts_used = fields.Text()

    company_id = fields.Many2one(
        'res.company', related='vehicle_id.company_id', store=True, readonly=True,
    )
    notes = fields.Text()
    cost_record_id = fields.Many2one('fleet.cost.record', string='Cost Record', readonly=True)

    # ── Project / Accounting Dimensions ─────────────────────────────────────
    project_id = fields.Many2one(
        'project.project', string='Project', tracking=True,
        help='Project the vehicle was on during maintenance. Used on Dr line of journal entry.',
    )
    ref_project_id = fields.Many2one(
        'project.project', string='Ref Project',
        compute='_compute_ref_project', store=True,
        help='Asset P&L dimension. Auto-filled from Project.',
    )

    # ── Accounting ───────────────────────────────────────────────────────────
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True, copy=False)
    journal_posted = fields.Boolean(
        string='Journal Posted', compute='_compute_journal_posted', store=True,
    )

    _sql_constraints = [
        ('cost_positive', 'CHECK(cost >= 0)', 'Cost must be positive!'),
        ('odometer_positive', 'CHECK(odometer >= 0)', 'Odometer must be positive!'),
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('vehicle_id', 'maintenance_type_id', 'date')
    def _compute_name(self):
        for m in self:
            if m.vehicle_id and m.maintenance_type_id and m.date:
                m.name = f"{m.vehicle_id.license_plate} - {m.maintenance_type_id.name} - {m.date}"
            else:
                m.name = 'New Maintenance'

    @api.depends('project_id')
    def _compute_ref_project(self):
        for rec in self:
            rec.ref_project_id = rec.project_id

    @api.depends('move_id', 'move_id.state')
    def _compute_journal_posted(self):
        for rec in self:
            rec.journal_posted = bool(rec.move_id and rec.move_id.state == 'posted')

    # ─────────────────────────────────────────────
    # ONCHANGE
    # ─────────────────────────────────────────────

    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        if self.vehicle_id:
            self.odometer = self.vehicle_id.odometer
            if self.vehicle_id.project_id:
                self.project_id = self.vehicle_id.project_id

    @api.onchange('service_provider_partner_id')
    def _onchange_service_provider_partner(self):
        if self.service_provider_partner_id:
            self.service_provider = self.service_provider_partner_id.name
            if self.service_provider_partner_id.street:
                self.service_location = self.service_provider_partner_id.contact_address

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('odometer', 'vehicle_id')
    def _check_odometer(self):
        for m in self:
            if m.vehicle_id and m.odometer:
                if m.vehicle_id.odometer and m.odometer < m.vehicle_id.odometer:
                    if m.date >= fields.Date.today():
                        raise ValidationError(_(
                            'Odometer (%s km) cannot be less than vehicle odometer (%s km)'
                        ) % (m.odometer, m.vehicle_id.odometer))

    @api.constrains('date', 'completion_date')
    def _check_dates(self):
        for m in self:
            if m.completion_date and m.date and m.completion_date < m.date:
                raise ValidationError(_('Completion date cannot be before maintenance date'))

    # ─────────────────────────────────────────────
    # CRUD
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        maintenances = super().create(vals_list)
        maintenances.vehicle_id._refresh_operational_state()
        return maintenances

    def write(self, vals):
        result = super().write(vals)
        if 'state' in vals:
            for m in self:
                if m.vehicle_id:
                    m.vehicle_id._refresh_operational_state()
                if vals['state'] == 'completed' and not m.completion_date:
                    m.write({'completion_date': fields.Date.today()})
        if 'odometer' in vals or 'date' in vals:
            for m in self:
                if not m.vehicle_id.odometer_date or m.date >= m.vehicle_id.odometer_date:
                    m.vehicle_id.write({'odometer': m.odometer, 'odometer_date': m.date})
        return result

    # ─────────────────────────────────────────────
    # WORKFLOW
    # ─────────────────────────────────────────────

    def action_start_maintenance(self):
        self.ensure_one()
        if self.state != 'scheduled':
            raise ValidationError(_('Only scheduled maintenance can be started!'))
        self.write({'state': 'in_progress'})

    def _update_maintenance_schedule_after_completion(self):
        self.ensure_one()
        schedule = self.schedule_id
        if not schedule:
            return

        completion_date = self.completion_date or fields.Date.today()
        schedule_vals = {}
        if schedule.schedule_by_time:
            schedule_vals['last_maintenance_date'] = completion_date
        if schedule.schedule_by_odometer:
            schedule_vals['last_maintenance_odometer'] = self.odometer

        if schedule_vals:
            schedule.write(schedule_vals)

        self.message_post(
            body=_(
                'Maintenance completed. Schedule <b>%s</b> updated with the actual '
                'completion date/meter. Next due values have been recalculated.'
            ) % schedule.display_name
        )

    def action_complete_maintenance(self):
        self.ensure_one()
        if self.state not in ['scheduled', 'in_progress']:
            raise ValidationError(_('Only scheduled or in-progress maintenance can be completed!'))

        if not self.cost_record_id and self.cost > 0:
            cost_category = self.env.ref(
                'fleet_operations_pro.cost_category_maintenance', raise_if_not_found=False
            )
            if not cost_category:
                cost_category = self.env['fleet.cost.category'].search(
                    [('name', 'ilike', 'maintenance')], limit=1
                )
            self.cost_record_id = self.env['fleet.cost.record'].create({
                'vehicle_id': self.vehicle_id.id,
                'category_id': cost_category.id if cost_category else False,
                'date': self.completion_date or fields.Date.today(),
                'amount': self.cost,
                'odometer': self.odometer,
                'description': f"Maintenance: {self.maintenance_type_id.name}\n{(self.description or '')[:100]}",
                'vendor': self.service_provider or '',
            }).id

        self.write({'state': 'completed', 'completion_date': fields.Date.today()})
        self._update_maintenance_schedule_after_completion()
        self._sync_linked_job_sheets()
        if self.vehicle_id:
            self.vehicle_id._refresh_operational_state()

        # Auto-post journal if configured
        if self.project_id:
            params = self.env['ir.config_parameter'].sudo()
            if int(params.get_param('fleet.maintenance_expense_account_id', 0)):
                try:
                    self.action_post_maintenance_journal()
                except ValidationError as e:
                    self.message_post(body=_('⚠️ Journal auto-post skipped: %s') % str(e))

    def action_cancel_maintenance(self):
        self.ensure_one()
        if self.state == 'completed':
            raise ValidationError(_('Cannot cancel completed maintenance!'))
        self.write({'state': 'cancelled'})
        if self.vehicle_id:
            self.vehicle_id._refresh_operational_state()

    def _sync_linked_job_sheets(self):
        """Close the workshop job when its fleet maintenance is completed."""
        self.ensure_one()
        if self.env.context.get('skip_job_sync'):
            return
        JobSheet = self.env.get('workshop.job.sheet')
        if JobSheet is None:
            return
        jobs = JobSheet.search([
            ('maintenance_id', '=', self.id),
            ('state', '!=', 'done'),
        ])
        for job in jobs:
            try:
                job.sudo().with_context(skip_maintenance_sync=True).action_done()
            except ValidationError as error:
                self.message_post(body=_(
                    'Workshop job %s is still open: %s',
                    job.display_name,
                    error,
                ))
            else:
                self.message_post(body=_(
                    'Workshop job %s was completed with this maintenance.',
                    job.display_name,
                ))

    # ─────────────────────────────────────────────
    # JOURNAL POSTING — Maintenance Expense
    # ─────────────────────────────────────────────

    def action_post_maintenance_journal(self):
        """
        Post maintenance/repair expense journal entry.

        ┌────────────────────────────────────────────────────────────────────┐
        │ S.No │ Account              │ Dimension            │ Dr   │ Cr     │
        │  1   │ Maintenance Expense  │ Asset + Ref Project  │  X   │        │
        │  2   │ Accounts Payable     │ -                    │      │  X     │
        └────────────────────────────────────────────────────────────────────┘
        """
        for rec in self:
            if rec.move_id:
                raise ValidationError(_('Journal entry %s already exists.') % rec.move_id.name)
            if not rec.cost or rec.cost <= 0:
                raise ValidationError(_('Maintenance cost must be greater than zero.'))

            params = self.env['ir.config_parameter'].sudo()
            expense_id = int(params.get_param('fleet.maintenance_expense_account_id', 0))
            payable_id = int(params.get_param('fleet.maintenance_payable_account_id', 0))
            journal_id = int(params.get_param('fleet.maintenance_journal_id', 0))

            if not expense_id:
                raise ValidationError(_('Configure Maintenance Expense Account in Fleet → Configuration → Settings.'))
            if not payable_id:
                raise ValidationError(_('Configure Maintenance Payable Account in Fleet → Configuration → Settings.'))
            if not journal_id:
                raise ValidationError(_('Configure Maintenance Journal in Fleet → Configuration → Settings.'))

            expense_acct = self.env['account.account'].browse(expense_id)
            payable_acct = self.env['account.account'].browse(payable_id)
            journal = self.env['account.journal'].browse(journal_id)

            ref_analytic = rec.ref_project_id.account_id if rec.ref_project_id else False
            dist = {str(ref_analytic.id): 100} if ref_analytic else {}

            line_vals = [
                {
                    'account_id': expense_acct.id,
                    'name': _('Maintenance Expense: %s / %s') % (
                        rec.vehicle_id.name, rec.ref_project_id.name if rec.ref_project_id else '-',
                    ),
                    'debit': rec.cost,
                    'credit': 0.0,
                    'analytic_distribution': dist,
                    'fleet_vehicle_id': rec.vehicle_id.id,
                    'fleet_ref_project_id': rec.ref_project_id.id if rec.ref_project_id else False,
                },
                {
                    'account_id': payable_acct.id,
                    'name': _('Maintenance Payable: %s') % rec.name,
                    'debit': 0.0,
                    'credit': rec.cost,
                },
            ]

            move = self.env['account.move'].create({
                'journal_id': journal.id,
                'date': rec.completion_date or rec.date,
                'ref': _('Maintenance Expense – %s') % rec.name,
                'move_type': 'entry',
                'line_ids': [(0, 0, v) for v in line_vals],
            })
            move.action_post()
            rec.move_id = move.id
            rec.message_post(body=_('Maintenance expense journal posted: %s') % move.name)

    def action_reverse_maintenance_journal(self):
        self.ensure_one()
        if not self.move_id:
            raise ValidationError(_('No journal entry to reverse.'))
        reversal = self.move_id._reverse_moves(
            default_values_list=[{'date': fields.Date.today(), 'ref': _('Reversal of %s') % self.move_id.name}]
        )
        reversal.action_post()
        self.move_id = False
