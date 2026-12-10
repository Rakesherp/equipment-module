# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class SparePartAllocation(models.Model):
    _name = "spare.part.allocation"
    _description = "Spare Part Allocation"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # ─────────────────────────────────────────────
    # BASIC INFO
    # ─────────────────────────────────────────────
    name = fields.Char(default='New', tracking=True)
    date = fields.Date(default=fields.Date.today)

    demand_id = fields.Many2one(
        'spare.part.demand', required=True, tracking=True,
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle', related='demand_id.vehicle_id', store=True,
    )
    project_id = fields.Many2one(
        'project.project', related='demand_id.project_id', store=True,
    )
    ref_project_id = fields.Many2one(
        'project.project',
        compute='_compute_ref_project',
        store=True,
        help='Asset P&L dimension. Auto-filled from Project.',
    )
    workshop_id = fields.Many2one(
        'workshop.branch', related='demand_id.workshop_id', store=True,
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse', required=True,
    )
    job_sheet_id = fields.Many2one(
        'workshop.job.sheet', required=True, tracking=True,
    )

    # ─────────────────────────────────────────────
    # LINES
    # ─────────────────────────────────────────────
    line_ids = fields.One2many(
        'spare.part.allocation.line', 'allocation_id', string='Allocated Parts',
    )
    total_qty = fields.Float(compute='_compute_totals', store=True)
    total_value = fields.Monetary(
        compute='_compute_totals', store=True, currency_field='currency_id',
        string='Total Value',
    )
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id,
    )

    # ─────────────────────────────────────────────
    # STOCK
    # ─────────────────────────────────────────────
    picking_id = fields.Many2one(
        'stock.picking', string='Stock Transfer', readonly=True,
    )

    # ─────────────────────────────────────────────
    # ACCOUNTING
    # ─────────────────────────────────────────────
    move_id = fields.Many2one(
        'account.move', string='Journal Entry', readonly=True, copy=False,
    )
    journal_posted = fields.Boolean(
        compute='_compute_journal_posted', store=True,
    )

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'),
        ('allocated', 'Allocated'),
        ('issued', 'Issued'),
        ('cancel', 'Cancelled'),
    ], default='draft', tracking=True)

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('project_id')
    def _compute_ref_project(self):
        for rec in self:
            rec.ref_project_id = rec.project_id

    @api.depends('move_id', 'move_id.state')
    def _compute_journal_posted(self):
        for rec in self:
            rec.journal_posted = bool(rec.move_id and rec.move_id.state == 'posted')

    @api.depends('line_ids.qty', 'line_ids.unit_price', 'line_ids.subtotal')
    def _compute_totals(self):
        for rec in self:
            rec.total_qty = sum(rec.line_ids.mapped('qty'))
            # Use unit_price (plain Float) instead of product.standard_price
            # (jsonb in Odoo 18) to avoid type errors
            rec.total_value = sum(rec.line_ids.mapped('subtotal'))

    # ─────────────────────────────────────────────
    # SEQUENCE
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                sequence = (
                        self.env["ir.sequence"].next_by_code(
                            "spare.part.allocation"
                        )
                        or "SPA"
                )

                demand_id = vals.get("demand_id")

                if demand_id:
                    demand = self.env["spare.part.demand"].browse(demand_id)

                    if demand.job_sheet_id:
                        vals["name"] = (
                            f"{sequence}-{demand.job_sheet_id.name}"
                        )
                    else:
                        vals["name"] = sequence

        return super().create(vals_list)

    # ─────────────────────────────────────────────
    # WORKFLOW
    # ─────────────────────────────────────────────

    @api.onchange('demand_id')
    def _onchange_demand_warehouse(self):
        workshop = self.demand_id.workshop_id
        if workshop and workshop.warehouse_id:
            self.warehouse_id = workshop.warehouse_id

    def action_allocate(self):
        if not (self.env.user.has_group('workshop_management.group_spare_allocation_user')
                or self.env.user.has_group('workshop_management.group_workshop_manager')):
            raise ValidationError(_('You do not have permission to allocate spare parts.'))
        for rec in self:
            if not rec.line_ids:
                raise ValidationError(_('Add at least one product before allocating.'))
            rec.state = 'allocated'

    def action_issue(self):
        """
        Issue allocated parts from the allocation warehouse.
        Stock is checked before validation. A shortage leaves the
        allocation in Allocated and does not create a transfer.
        """
        if not (self.env.user.has_group('workshop_management.group_spare_allocation_user')
                or self.env.user.has_group('workshop_management.group_workshop_manager')):
            raise ValidationError(_('You do not have permission to issue spare parts.'))
        for rec in self:
            if rec.state != 'allocated':
                raise ValidationError(_('Only allocated items can be issued.'))
            try:
                rec._create_stock_picking()
            except ValidationError:
                raise
            rec.state = 'issued'

    def action_cancel(self):
        for rec in self:
            rec.state = 'cancel'

    # ─────────────────────────────────────────────
    # STOCK INTEGRATION — FIXED
    # ─────────────────────────────────────────────

    def _internal_picking_locations(self):
        """Internal transfer of the warehouse selected on this allocation."""
        self.ensure_one()
        warehouse = self.warehouse_id
        if not warehouse:
            raise ValidationError(_('Select a warehouse before issuing spare parts.'))
        picking_type = warehouse.int_type_id
        if not picking_type:
            raise ValidationError(_(
                'Warehouse "%(warehouse)s" has no internal transfer operation. '
                'Configure it under Inventory → Configuration → Warehouses.',
                warehouse=warehouse.display_name,
            ))
        source = picking_type.default_location_src_id or warehouse.lot_stock_id
        destination = picking_type.default_location_dest_id
        if not source or not destination:
            raise ValidationError(_(
                'Set the default source and destination on the internal transfer '
                'operation of warehouse "%(warehouse)s".',
                warehouse=warehouse.display_name,
            ))
        return picking_type, source, destination

    def _create_stock_picking(self):
        """
        Move parts with the allocation warehouse's internal transfer.
        Availability is checked after reservation. A shortage raises
        ValidationError, and the whole issue is rolled back.
        """
        self.ensure_one()
        picking_type, source, destination = self._internal_picking_locations()

        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id,
            'location_id': source.id,
            'location_dest_id': destination.id,
            'origin': self.name,
            'company_id': picking_type.company_id.id,
        })

        for line in self.line_ids:
            self.env['stock.move'].create({
                'name': line.product_id.name,
                'product_id': line.product_id.id,
                'product_uom_qty': line.qty,
                'product_uom': line.product_id.uom_id.id,
                'picking_id': picking.id,
                'location_id': picking.location_id.id,
                'location_dest_id': picking.location_dest_id.id,
            })

        picking.action_confirm()
        picking.action_assign()

        # Odoo 18 keeps the reserved quantity on stock.move.quantity.
        unavailable = []
        for move in picking.move_ids:
            if move.state not in ('assigned', 'done'):
                unavailable.append(
                    _('• %(product)s: requested %(requested)s, available %(available)s',
                      product=move.product_id.display_name,
                      requested=move.product_uom_qty,
                      available=move.quantity)
                )

        if unavailable:
            raise ValidationError(_(
                'Insufficient stock in warehouse "%(warehouse)s":\n%(lines)s\n\n'
                'Nothing was issued. Restock that warehouse and try again.',
                warehouse=self.warehouse_id.display_name,
                lines='\n'.join(unavailable),
            ))

        # All stock available — validate without wizard popup
        picking.with_context(
            skip_immediate=True,
            skip_backorder=True,
        ).button_validate()

        self.picking_id = picking.id

    def action_create_work_order(self):
        """
        FIX 4: Creates work order with:
          - complaint from job sheet
          - root_cause from linked diagnosis
          - work_order_line records from allocation lines (with unit_price)
        """
        self.ensure_one()
        if not (self.env.user.has_group('workshop_management.group_spare_allocation_user')
                or self.env.user.has_group('workshop_management.group_workshop_technician')):
            raise ValidationError(_('You do not have permission to create a work order from this allocation.'))
        if not self.job_sheet_id:
            raise ValidationError(_('Link this allocation to a job sheet before creating a work order.'))

        complaint = self.job_sheet_id.complaint or ''
        # Get root_cause from linked diagnosis
        root_cause = ''
        if self.demand_id and self.demand_id.diagnosis_id:
            root_cause = self.demand_id.diagnosis_id.root_cause or ''

        work_order = self.env['workshop.work.order'].create({
            'job_sheet_id': self.job_sheet_id.id,
            'vehicle_id': self.vehicle_id.id,
            'workshop_id': self.workshop_id.id,
            'complaint': complaint,          # FIX 4
            'root_cause': root_cause,        # FIX 4
        })

        # FIX 4: create work order lines from allocation lines
        for line in self.line_ids:
            self.env['workshop.work.order.line'].create({
                'work_order_id': work_order.id,
                'product_id': line.product_id.id,
                'description': line.product_id.name,
                'qty': line.qty,
                'price_unit': line.unit_price,
            })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.work.order',
            'view_mode': 'form',
            'res_id': work_order.id,
        }

    # ─────────────────────────────────────────────
    # JOURNAL POSTING — Spare Parts Expense
    # ─────────────────────────────────────────────

    def action_post_spare_journal(self):
        """
        Post spare parts consumption journal entry.

        ┌─────────────────────────────────────────────────────────┐
        │ S.No │ Account           │ Dimension      │  Dr  │  Cr │
        │  1   │ Spare Expense     │ Asset+Ref Proj │  X   │     │
        │  2   │ Stock Interim     │ -              │      │  X  │
        └─────────────────────────────────────────────────────────┘
        """
        for rec in self:
            if rec.move_id:
                raise ValidationError(
                    _('Journal entry %s already exists.') % rec.move_id.name
                )
            if not rec.total_value or rec.total_value <= 0:
                raise ValidationError(
                    _('Total spare parts value is zero. '
                      'Ensure products have a cost price set.')
                )

            params = self.env['ir.config_parameter'].sudo()
            expense_id = int(params.get_param('fleet.spare_expense_account_id', 0))
            interim_id = int(params.get_param('fleet.spare_stock_interim_account_id', 0))
            journal_id = int(params.get_param('fleet.spare_journal_id', 0))

            if not expense_id:
                raise ValidationError(
                    _('Configure Spare Parts Expense Account in '
                      'Fleet → Configuration → Settings.')
                )
            if not interim_id:
                raise ValidationError(
                    _('Configure Stock Interim Account in '
                      'Fleet → Configuration → Settings.')
                )
            if not journal_id:
                raise ValidationError(
                    _('Configure Spare Parts Journal in '
                      'Fleet → Configuration → Settings.')
                )

            expense_acct = self.env['account.account'].browse(expense_id)
            interim_acct = self.env['account.account'].browse(interim_id)
            journal = self.env['account.journal'].browse(journal_id)

            ref_analytic = (
                rec.ref_project_id.account_id if rec.ref_project_id else False
            )
            dist = {str(ref_analytic.id): 100} if ref_analytic else {}

            line_vals = [
                # Dr — Spare Parts Expense
                {
                    'account_id': expense_acct.id,
                    'name': _('Spare Parts Expense: %s / %s') % (
                        rec.vehicle_id.name if rec.vehicle_id else '-',
                        rec.ref_project_id.name if rec.ref_project_id else '-',
                    ),
                    'debit': rec.total_value,
                    'credit': 0.0,
                    'analytic_distribution': dist,
                    # fleet_asset / fleet_ref_asset are Char (license plate)
                    # fleet_project_id / fleet_ref_project_id are Many2one
                    'fleet_ref_asset': (
                        rec.vehicle_id.license_plate
                        if rec.vehicle_id else ''
                    ),
                    'fleet_project_id': (
                        rec.project_id.id if rec.project_id else False
                    ),
                },
                # Cr — Stock Interim
                {
                    'account_id': interim_acct.id,
                    'name': _('Stock Interim – Spare Issue: %s') % rec.name,
                    'debit': 0.0,
                    'credit': rec.total_value,
                },
            ]

            move = self.env['account.move'].create({
                'journal_id': journal.id,
                'date': rec.date or fields.Date.today(),
                'ref': _('Spare Parts Expense – %s') % rec.name,
                'move_type': 'entry',
                'line_ids': [(0, 0, v) for v in line_vals],
            })
            move.action_post()
            rec.move_id = move.id
            rec.message_post(
                body=_('Spare parts journal posted: %s  |  Value: %s')
                % (move.name, rec.total_value)
            )

    def action_reverse_spare_journal(self):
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


# ─────────────────────────────────────────────
# LINE MODEL
# ─────────────────────────────────────────────

class SparePartAllocationLine(models.Model):
    _name = "spare.part.allocation.line"
    _description = "Spare Part Allocation Line"

    allocation_id = fields.Many2one(
        'spare.part.allocation', ondelete='cascade',
    )
    product_id = fields.Many2one('product.product', required=True)
    qty = fields.Float(default=1.0)
    uom_id = fields.Many2one(
        'uom.uom', related='product_id.uom_id', store=True,
    )
    unit_price = fields.Float(
        string='Unit Cost',
        digits='Product Price',
        help='Auto-filled from product cost price.',
    )
    subtotal = fields.Float(
        compute='_compute_subtotal', store=True, string='Subtotal',
    )

    @api.depends('qty', 'unit_price')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * (line.unit_price or 0.0)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        """Auto-fill unit_price from product standard_price via ORM."""
        for line in self:
            if line.product_id:
                # Use ORM to read standard_price — handles company-dependent
                # jsonb field correctly without direct DB column access
                line.unit_price = line.product_id.standard_price or 0.0