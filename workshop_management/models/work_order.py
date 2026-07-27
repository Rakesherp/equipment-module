# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class WorkshopWorkOrder(models.Model):
    _name = "workshop.work.order"
    _description = "Workshop Work Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char(string='Work Order', default='New', tracking=True)

    job_sheet_id = fields.Many2one(
        'workshop.job.sheet', required=True, tracking=True)
    vehicle_id = fields.Many2one(
        'fleet.vehicle', required=True, tracking=True)
    project_id = fields.Many2one(
        'project.project', related='vehicle_id.project_id', store=True)
    workshop_id = fields.Many2one('workshop.branch')
    technician_id = fields.Many2one('hr.employee', tracking=True)

    start_date = fields.Datetime(string='Issued')
    end_date = fields.Datetime(string='Completed')

    # ── PDF header fields ────────────────────────────────────────────────────
    vendor = fields.Char(
        string='Vendor',
        help='Vendor / supplier name for this work order.')
    assigned_to = fields.Char(
        string='Assigned To',
        help='Person assigned to complete this work order.')
    technician_notes = fields.Text(
        string='Technician Notes',
        help='Notes written by the technician on completion.')

    # ── Complaint / Root Cause ───────────────────────────────────────────────
    complaint = fields.Text(
        string='Complaint / Notes',
        help='Auto-filled from Job Sheet complaint.')
    root_cause = fields.Text(
        string='Root Cause',
        help='Auto-filled from Diagnosis root cause.')

    # ── Vehicle Information (auto-populated for PDF) ─────────────────────────
    # PDF layout:
    #   Kilometers  {odometer}      Type:      {vehicle_type}
    #   Unit #:     {vehicle_name}  Operator:  {vehicle_operator}
    #   Tag #:      {vehicle_tag}   Serial #:  {vehicle_serial}
    vehicle_tag = fields.Char(
        string='Tag #',
        compute='_compute_vehicle_info', store=True,
        help='License plate used as Tag in the PDF.')
    vehicle_serial = fields.Char(
        string='Serial #',
        compute='_compute_vehicle_info', store=True,
        help='VIN / Serial number from fleet.vehicle.')
    vehicle_type = fields.Char(
        string='Type',
        compute='_compute_vehicle_info', store=True,
        help='Vehicle type/category from fleet.vehicle.')
    vehicle_operator = fields.Char(
        string='Operator',
        compute='_compute_vehicle_info', store=True,
        help='Assigned driver/operator from fleet.vehicle.')
    vehicle_kilometers = fields.Float(
        string='Kilometers',
        compute='_compute_vehicle_info', store=True,
        help='Current odometer reading from fleet.vehicle.')

    @api.depends('vehicle_id', 'vehicle_id.license_plate',
                 'vehicle_id.vin_sn', 'vehicle_id.asset_type',
                 'vehicle_id.current_driver_id', 'vehicle_id.odometer')
    def _compute_vehicle_info(self):
        for rec in self:
            v = rec.vehicle_id
            if v:
                rec.vehicle_tag = v.license_plate or ''
                rec.vehicle_serial = v.vin_sn or ''
                # asset_type is a Selection field (not Many2one)
                rec.vehicle_type = dict(v._fields['asset_type'].selection).get(
                    v.asset_type, v.asset_type or '')
                # current_driver_id is a computed Many2one to fleet.driver
                rec.vehicle_operator = v.current_driver_id.name if v.current_driver_id else ''
                rec.vehicle_kilometers = v.odometer or 0.0
            else:
                rec.vehicle_tag = ''
                rec.vehicle_serial = ''
                rec.vehicle_type = ''
                rec.vehicle_operator = ''
                rec.vehicle_kilometers = 0.0

    # ── Odometer ─────────────────────────────────────────────────────────────
    primary_meter_id = fields.Many2one(
        'fleet.asset.odometer', string='Primary Meter',
        compute='_compute_primary_meter', store=False)
    primary_meter_type = fields.Char(
        compute='_compute_primary_meter', store=False)
    primary_meter_uom = fields.Char(
        compute='_compute_primary_meter', store=False)
    primary_meter_api_driven = fields.Boolean(
        compute='_compute_primary_meter', store=False)
    starting_odometer = fields.Float(
        string='Starting Odometer', digits=(16, 2), tracking=True)
    ending_odometer = fields.Float(
        string='Ending Odometer', digits=(16, 2), tracking=True)
    odometer_updated = fields.Boolean(
        string='Odometer Updated', readonly=True)

    # ── Materials (Spare Parts) ───────────────────────────────────────────────
    line_ids = fields.One2many(
        'workshop.work.order.line', 'work_order_id', string='Parts Used')
    total_material_cost = fields.Float(
        compute='_compute_totals', store=True, string='Parts Total')
    total_qty = fields.Float(
        compute='_compute_totals', store=True)

    # ── Labor Details ─────────────────────────────────────────────────────────
    labor_ids = fields.One2many(
        'workshop.work.order.labor', 'work_order_id', string='Labor Details')
    total_labor_cost = fields.Float(
        compute='_compute_totals', store=True, string='Labor Total')

    # ── Grand Total ───────────────────────────────────────────────────────────
    grand_total = fields.Float(
        compute='_compute_totals', store=True, string='Grand Total')

    # ── Status ────────────────────────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'), ('in_progress', 'In Progress'),
        ('done', 'Done'), ('cancel', 'Cancelled'),
    ], default='draft', tracking=True)

    picking_id = fields.Many2one('stock.picking', readonly=True)

    # ── Sequence ──────────────────────────────────────────────────────────────
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('workshop.work.order')
                    or 'WO')
        return super().create(vals_list)

    # ── Computes ──────────────────────────────────────────────────────────────
    def _compute_primary_meter(self):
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
                meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', rec.vehicle_id.id),
                ], limit=1)
            rec.primary_meter_id = meter
            rec.primary_meter_type = meter.odometer_type_id.name if meter else ''
            rec.primary_meter_uom = meter.uom if meter else ''
            rec.primary_meter_api_driven = meter.is_api_driven if meter else False

    @api.depends('line_ids.subtotal', 'line_ids.qty',
                 'labor_ids.cost')
    def _compute_totals(self):
        for rec in self:
            parts = sum(rec.line_ids.mapped('subtotal'))
            labor = sum(rec.labor_ids.mapped('cost'))
            rec.total_material_cost = parts
            rec.total_qty = sum(rec.line_ids.mapped('qty'))
            rec.total_labor_cost = labor
            rec.grand_total = parts + labor

    # ── Onchange ──────────────────────────────────────────────────────────────
    @api.onchange('vehicle_id')
    def _onchange_vehicle_id(self):
        if not self.vehicle_id:
            self.starting_odometer = 0.0
            return
        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)
        self.starting_odometer = (
            meter.current_value if meter
            else self.vehicle_id.odometer or 0.0)

    @api.onchange('job_sheet_id')
    def _onchange_job_sheet_id(self):
        if self.job_sheet_id:
            self.complaint = self.job_sheet_id.complaint or ''

    # ── Constraints ───────────────────────────────────────────────────────────
    # @api.constrains('end_date', 'start_date')
    # def _check_dates(self):
    #     for rec in self:
    #         if rec.end_date and rec.start_date and rec.end_date < rec.start_date:
    #             raise ValidationError(
    #                 _('Completed date cannot be before Issued date.'))

    # ── Workflow ──────────────────────────────────────────────────────────────
    def action_start(self):
        for rec in self:
            if not rec.starting_odometer and rec.vehicle_id:
                meter = self.env['fleet.asset.odometer'].search([
                    ('vehicle_id', '=', rec.vehicle_id.id),
                    ('is_primary', '=', True),
                ], limit=1)
                rec.starting_odometer = (
                    meter.current_value if meter
                    else rec.vehicle_id.odometer or 0.0)
            rec.write({
                'state': 'in_progress',
                'start_date': fields.Datetime.now()})

    def action_complete(self):
        for rec in self:
            rec.write({
                'state': 'done',
                'end_date': fields.Datetime.now()})
            if rec.ending_odometer and rec.vehicle_id:
                rec._write_back_odometer()

    def action_cancel(self):
        for rec in self:
            rec.state = 'cancel'

    def action_print_work_order(self):
        return self.env.ref(
            'workshop_management.action_report_work_order'
        ).report_action(self)

    # ── Odometer writeback ────────────────────────────────────────────────────
    def _write_back_odometer(self):
        self.ensure_one()
        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)
        today = fields.Date.today()
        vehicle = self.vehicle_id
        if meter:
            if self.ending_odometer > meter.current_value:
                meter.sudo().write({
                    'current_value': self.ending_odometer,
                    'last_updated': fields.Datetime.now()})
                self.odometer_updated = True
                self.message_post(
                    body=_('Odometer updated: %s → %s %s')
                    % (meter.current_value, self.ending_odometer,
                       meter.uom or ''))
        else:
            if (self.ending_odometer > (vehicle.odometer or 0)
                    and (not vehicle.odometer_date
                         or today >= vehicle.odometer_date)):
                vehicle.sudo().write({
                    'odometer': self.ending_odometer,
                    'odometer_date': today})
                self.odometer_updated = True
        if (self.odometer_updated
                and (not vehicle.odometer_date
                     or today >= vehicle.odometer_date)):
            vehicle.sudo().write({
                'odometer': self.ending_odometer,
                'odometer_date': today})


# ── Labor Line Model ──────────────────────────────────────────────────────────

class WorkshopWorkOrderLabor(models.Model):
    _name = "workshop.work.order.labor"
    _description = "Work Order Labor"

    work_order_id = fields.Many2one(
        'workshop.work.order', ondelete='cascade', required=True)
    labor = fields.Char(
        string='Labor', required=True,
        help='Technician / labor name.')
    description = fields.Char(string='Description')
    hours = fields.Float(string='Hours', digits=(10, 2))
    rate = fields.Float(string='Rate', digits='Product Price')
    cost = fields.Float(
        string='Cost', compute='_compute_cost',
        store=True, digits='Product Price')

    @api.depends('hours', 'rate')
    def _compute_cost(self):
        for rec in self:
            rec.cost = rec.hours * rec.rate