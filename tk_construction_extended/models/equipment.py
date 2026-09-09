# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ConstructionEquipmentCategory(models.Model):
    _name = 'construction.equipment.category'
    _description = "Equipment Category"

    name = fields.Char(string="Category", required=True)
    inspection_template_id = fields.Many2one('construction.inspection.template', string="Default Inspection Template")
    pm_task_template_ids = fields.One2many('construction.pm.task.template', 'category_id', string="Default PM Tasks")


class ConstructionEquipment(models.Model):
    _name = 'construction.equipment'
    _description = "Construction Equipment / Asset"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Asset Name", required=True, tracking=True)
    asset_code = fields.Char(string="Asset Code", required=True, copy=False, readonly=True,
                              default=lambda self: _('New'), tracking=True)
    category_id = fields.Many2one('construction.equipment.category', string="Category", tracking=True)
    image = fields.Binary(string="Image")

    manufacturer = fields.Char(string="Manufacturer")
    model = fields.Char(string="Model")
    serial_number = fields.Char(string="Serial Number")
    vendor_id = fields.Many2one('res.partner', string="Vendor")
    purchase_date = fields.Date(string="Purchase Date")
    purchase_cost = fields.Monetary(string="Purchase Cost")
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    warranty_from = fields.Date(string="Warranty From")
    warranty_to = fields.Date(string="Warranty To")
    is_under_warranty = fields.Boolean(string="Under Warranty", compute="_compute_is_under_warranty")

    site_id = fields.Many2one('tk.construction.site', string="Project")
    project_id = fields.Many2one('tk.construction.project', string="Current Sub Project", tracking=True)
    department_id = fields.Many2one('construction.department', string="Department")
    responsible_id = fields.Many2one('hr.employee', string="Responsible Person")

    meter_type = fields.Selection([
        ('hours', 'Hours'),
        ('km', 'Kilometers'),
        ('none', 'Not Metered')], string="Meter Type", default='hours')
    current_reading = fields.Float(string="Current Reading")
    status = fields.Selection([
        ('working', 'Working'),
        ('idle', 'Idle'),
        ('under_maintenance', 'Under Maintenance'),
        ('breakdown', 'Breakdown'),
        ('scrapped', 'Scrapped')], string="Status", default='working', tracking=True)

    # Depreciation / operating cost basis (used by analytics.py)
    depreciation_cost_per_hour = fields.Monetary(string="Depreciation Cost / Hour")
    fuel_cost_per_hour = fields.Monetary(string="Fuel Cost / Hour")
    operator_cost_per_hour = fields.Monetary(string="Operator Cost / Hour")

    transfer_ids = fields.One2many('construction.equipment.transfer', 'equipment_id', string="Transfer History")
    meter_reading_ids = fields.One2many('construction.equipment.meter.reading', 'equipment_id', string="Meter Readings")
    inspection_ids = fields.One2many('construction.equipment.inspection', 'equipment_id', string="Inspections")
    maintenance_request_ids = fields.One2many('construction.maintenance.request', 'equipment_id',
                                               string="Maintenance Requests")
    maintenance_workorder_ids = fields.One2many('construction.maintenance.workorder', 'equipment_id',
                                                 string="Maintenance Work Orders")
    pm_schedule_ids = fields.One2many('construction.pm.schedule', 'equipment_id', string="PM Schedules")
    availability_ids = fields.One2many('construction.equipment.availability', 'equipment_id', string="Availability Log")

    transfer_count = fields.Integer(compute="_compute_counts")
    maintenance_count = fields.Integer(compute="_compute_counts")
    inspection_count = fields.Integer(compute="_compute_counts")
    breakdown_count = fields.Integer(compute="_compute_counts")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('asset_code', _('New')) == _('New'):
                vals['asset_code'] = self.env['ir.sequence'].next_by_code('construction.equipment') or _('New')
        return super().create(vals_list)

    @api.depends('warranty_from', 'warranty_to')
    def _compute_is_under_warranty(self):
        today = fields.Date.today()
        for rec in self:
            rec.is_under_warranty = bool(
                rec.warranty_from and rec.warranty_to and rec.warranty_from <= today <= rec.warranty_to)

    def _compute_counts(self):
        for rec in self:
            rec.transfer_count = len(rec.transfer_ids)
            rec.maintenance_count = len(rec.maintenance_workorder_ids)
            rec.inspection_count = len(rec.inspection_ids)
            rec.breakdown_count = self.env['construction.maintenance.request'].search_count(
                [('equipment_id', '=', rec.id), ('request_type', '=', 'breakdown')])

    def action_view_transfers(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Transfer History'),
            'res_model': 'construction.equipment.transfer', 'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id}, 'view_mode': 'list,form', 'target': 'current'
        }

    def action_view_maintenance(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Maintenance Work Orders'),
            'res_model': 'construction.maintenance.workorder', 'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id}, 'view_mode': 'list,form', 'target': 'current'
        }

    def action_view_inspections(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Inspections'),
            'res_model': 'construction.equipment.inspection', 'domain': [('equipment_id', '=', self.id)],
            'context': {'default_equipment_id': self.id}, 'view_mode': 'list,form', 'target': 'current'
        }

    def action_view_breakdowns(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Breakdown Requests'),
            'res_model': 'construction.maintenance.request',
            'domain': [('equipment_id', '=', self.id), ('request_type', '=', 'breakdown')],
            'context': {'default_equipment_id': self.id, 'default_request_type': 'breakdown'},
            'view_mode': 'list,form', 'target': 'current'
        }


class ConstructionEquipmentTransfer(models.Model):
    _name = 'construction.equipment.transfer'
    _description = "Equipment Site Transfer / Allocation History"
    _inherit = ['mail.thread']
    _order = 'transfer_date desc, id desc'

    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, ondelete='cascade')
    from_project_id = fields.Many2one('tk.construction.project', string="From Sub Project")
    to_project_id = fields.Many2one('tk.construction.project', string="To Sub Project", required=True)
    transfer_date = fields.Date(string="Transfer Date", default=fields.Date.today, required=True)
    transferred_by = fields.Many2one('res.users', string="Transferred By", default=lambda self: self.env.user)
    remarks = fields.Char(string="Remarks")
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft', string="Status")

    def action_confirm_transfer(self):
        for rec in self:
            if rec.state == 'done':
                raise UserError(
                    _("This equipment transfer is already completed.")
                )

            if rec.equipment_id.project_id != rec.from_project_id:
                raise UserError(
                    _(
                        "The equipment's current project has changed. "
                        "Please verify the transfer before confirming."
                    )
                )

            rec.equipment_id.write({
                'project_id': rec.to_project_id.id,
                'site_id': rec.to_project_id.construction_site_id.id,
            })

            rec.state = 'done'

    @api.constrains('from_project_id', 'to_project_id')
    def _check_projects(self):
        for rec in self:
            if (
                    rec.from_project_id
                    and rec.to_project_id
                    and rec.from_project_id == rec.to_project_id
            ):
                raise ValidationError(
                    _("From Sub Project and To Sub Project cannot be the same.")
                )

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        for rec in self:
            if rec.equipment_id:
                rec.from_project_id = rec.equipment_id.project_id


class ConstructionEquipmentMeterReading(models.Model):
    _name = 'construction.equipment.meter.reading'
    _description = "Equipment Meter Reading"
    _order = 'date desc, id desc'

    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, ondelete='cascade')
    date = fields.Date(string="Date", default=fields.Date.today, required=True)
    previous_reading = fields.Float(string="Previous Reading", readonly=True)
    current_reading = fields.Float(string="Current Reading", required=True)
    usage = fields.Float(string="Usage", compute="_compute_usage", store=True)
    recorded_by = fields.Many2one('res.users', string="Recorded By", default=lambda self: self.env.user)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('equipment_id') and 'previous_reading' not in vals:
                equipment = self.env['construction.equipment'].browse(vals['equipment_id'])
                vals['previous_reading'] = equipment.current_reading
        records = super().create(vals_list)
        for rec in records:
            if rec.current_reading < rec.previous_reading:
                raise UserError(_("Current reading cannot be less than the previous reading."))
            rec.equipment_id.current_reading = rec.current_reading
        return records

    @api.depends('previous_reading', 'current_reading')
    def _compute_usage(self):
        for rec in self:
            rec.usage = rec.current_reading - rec.previous_reading
