# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


REQUEST_TYPES = [
    ('breakdown', 'Breakdown'),
    ('preventive', 'Preventive Maintenance'),
    ('inspection', 'Inspection'),
    ('service', 'Service'),
    ('calibration', 'Calibration'),
    ('electrical', 'Electrical'),
    ('mechanical', 'Mechanical'),
    ('civil', 'Civil'),
    ('plumbing', 'Plumbing'),
    ('safety', 'Safety')]


class ConstructionMaintenanceRequest(models.Model):
    _name = 'construction.maintenance.request'
    _description = "Equipment Maintenance Request"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Request No.", readonly=True, copy=False, default=lambda self: _('New'))
    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, tracking=True)
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", tracking=True)
    site_id = fields.Many2one('tk.construction.site', string="Project", related='project_id.construction_site_id',
                               store=True)
    request_type = fields.Selection(REQUEST_TYPES, string="Request Type", default='breakdown',
                                     required=True, tracking=True)
    source = fields.Selection([
        ('manual', 'Manually Reported'),
        ('inspection_failure', 'Failed Daily Inspection'),
        ('pm_due', 'Preventive Maintenance Due')], string="Source", default='manual')
    inspection_id = fields.Many2one('construction.equipment.inspection', string="Source Inspection", readonly=True)
    pm_schedule_id = fields.Many2one('construction.pm.schedule', string="Source PM Schedule", readonly=True)
    pm_task_id = fields.Many2one('construction.pm.schedule.task', string="Source PM Task", readonly=True)

    date = fields.Datetime(string="Reported Date", default=fields.Datetime.now, required=True)
    reported_by = fields.Many2one('res.users', string="Reported By", default=lambda self: self.env.user)
    priority = fields.Selection([
        ('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('critical', 'Critical')],
        string="Priority", default='medium', tracking=True)
    equipment_status = fields.Selection([('working', 'Working'), ('stopped', 'Stopped')],
                                         string="Equipment Status", default='working')
    issue_description = fields.Text(string="Issue Description", required=True)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('assigned', 'Technician Assigned'),
        ('diagnosis', 'Diagnosis'),
        ('converted', 'Converted to Work Order'),
        ('rejected', 'Rejected'),
        ('closed', 'Closed')], string="Status", default='draft', tracking=True)

    technician_id = fields.Many2one('hr.employee', string="Assigned Technician", tracking=True)
    reviewed_by = fields.Many2one('res.users', string="Reviewed By (Supervisor)")
    diagnosis_notes = fields.Text(string="Diagnosis Notes")
    reject_reason = fields.Char(string="Rejection Reason")
    workorder_id = fields.Many2one('construction.maintenance.workorder', string="Work Order", readonly=True, copy=False)
    is_under_warranty = fields.Boolean(related='equipment_id.is_under_warranty', string="Under Warranty")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.maintenance.request') or _('New')
        return super().create(vals_list)

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        for rec in self:
            rec.project_id = rec.equipment_id.project_id.id

    def action_submit(self):
        self.write({'state': 'submitted', 'reviewed_by': self.env.user.id})

    def action_assign_technician(self):
        for rec in self:
            if not rec.technician_id:
                raise UserError(_("Please select a technician to assign."))
            rec.state = 'assigned'
            rec.equipment_id.status = 'under_maintenance'

    def action_start_diagnosis(self):
        self.write({'state': 'diagnosis'})

    def action_reject(self):
        for rec in self:
            if not rec.reject_reason:
                raise UserError(_("Please specify a rejection reason."))
            rec.state = 'rejected'

    def action_create_work_order(self):
        for rec in self:
            if rec.workorder_id:
                raise UserError(_("A work order already exists for this request."))
            workorder = self.env['construction.maintenance.workorder'].create({
                'request_id': rec.id,
                'equipment_id': rec.equipment_id.id,
                'project_id': rec.project_id.id,
                'maintenance_type': rec.request_type,
                'priority': rec.priority,
                'technician_id': rec.technician_id.id,
                'problem': rec.issue_description,
                'diagnosis': rec.diagnosis_notes,
            })
            rec.workorder_id = workorder.id
            rec.state = 'converted'
            return {
                'type': 'ir.actions.act_window',
                'name': _('Maintenance Work Order'),
                'res_model': 'construction.maintenance.workorder',
                'res_id': workorder.id,
                'view_mode': 'form',
                'target': 'current'
            }

    def action_close(self):
        self.write({'state': 'closed'})
        self.mapped('equipment_id').filtered(lambda e: e.status == 'under_maintenance').write({'status': 'working'})
        for rec in self.filtered('pm_task_id'):
            rec.pm_task_id.write({
                'last_done_date': fields.Date.today(),
                'last_done_reading': rec.equipment_id.current_reading,
                'state': 'ok',
            })

    def action_view_work_order(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Work Order'),
            'res_model': 'construction.maintenance.workorder', 'res_id': self.workorder_id.id,
            'view_mode': 'form', 'target': 'current'
        }


class ConstructionMaintenanceWorkorder(models.Model):
    _name = 'construction.maintenance.workorder'
    _description = "Maintenance Work Order"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="WO No.", readonly=True, copy=False, default=lambda self: _('New'))
    request_id = fields.Many2one('construction.maintenance.request', string="Maintenance Request")
    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, tracking=True)
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", tracking=True)
    site_id = fields.Many2one('tk.construction.site', string="Project", related='project_id.construction_site_id',
                               store=True)
    maintenance_type = fields.Selection(REQUEST_TYPES, string="Maintenance Type", default='breakdown')
    priority = fields.Selection([
        ('low', 'Low'), ('medium', 'Medium'), ('high', 'High'), ('critical', 'Critical')],
        string="Priority", default='medium')
    reported_date = fields.Datetime(string="Reported Date", default=fields.Datetime.now)
    technician_id = fields.Many2one('hr.employee', string="Technician", tracking=True)
    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    problem = fields.Text(string="Problem Reported")
    diagnosis = fields.Text(string="Diagnosis")
    work_performed = fields.Text(string="Work Performed")

    spare_line_ids = fields.One2many('construction.maintenance.spare.line', 'workorder_id', string="Spare Parts")
    labour_line_ids = fields.One2many('construction.maintenance.labour.line', 'workorder_id', string="Labour")
    vendor_service_ids = fields.One2many('construction.maintenance.vendor.service', 'workorder_id',
                                          string="External Vendor Services")
    other_cost = fields.Monetary(string="Other Expenses")

    parts_cost = fields.Monetary(string="Parts Cost", compute="_compute_costs", store=True)
    labour_cost = fields.Monetary(string="Labour Cost", compute="_compute_costs", store=True)
    external_cost = fields.Monetary(string="External Service Cost", compute="_compute_costs", store=True)
    total_cost = fields.Monetary(string="Total Maintenance Cost", compute="_compute_costs", store=True)

    is_high_value = fields.Boolean(string="High Value (Needs Escalated Approval)", compute="_compute_costs", store=True)

    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'In Progress'),
        ('testing', 'Testing'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Approved'),
        ('closed', 'Closed'),
        ('rejected', 'Rejected'),
        ('cancel', 'Cancelled')], string="Status", default='draft', tracking=True)

    # Approval chain (per company escalation policy)
    maintenance_engineer_id = fields.Many2one('res.users', string="Maintenance Engineer")
    site_engineer_id = fields.Many2one('res.users', string="Site Engineer")
    project_manager_id = fields.Many2one('res.users', string="Project Manager")
    regional_manager_id = fields.Many2one('res.users', string="Regional Manager")

    engineer_approved = fields.Boolean(readonly=True)
    site_engineer_approved = fields.Boolean(readonly=True)
    pm_approved = fields.Boolean(readonly=True)
    regional_approved = fields.Boolean(readonly=True)

    is_under_warranty = fields.Boolean(related='equipment_id.is_under_warranty', string="Under Warranty")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.maintenance.workorder') or _('New')
        return super().create(vals_list)

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        for rec in self:
            rec.project_id = rec.equipment_id.project_id.id

    @api.depends('spare_line_ids.total_cost', 'labour_line_ids.cost', 'vendor_service_ids.cost', 'other_cost')
    def _compute_costs(self):
        icp = self.env['ir.config_parameter'].sudo()
        threshold = float(icp.get_param('tk_construction_extended.maintenance_high_value_threshold', 50000.0))
        for rec in self:
            parts = sum(rec.spare_line_ids.mapped('total_cost'))
            labour = sum(rec.labour_line_ids.mapped('cost'))
            external = sum(rec.vendor_service_ids.mapped('cost'))
            rec.parts_cost = parts
            rec.labour_cost = labour
            rec.external_cost = external
            rec.total_cost = parts + labour + external + rec.other_cost
            rec.is_high_value = rec.total_cost > threshold

    def action_start(self):
        for rec in self:
            rec.state = 'in_progress'
            rec.equipment_id.status = 'under_maintenance'

    def action_testing(self):
        self.write({'state': 'testing'})

    def action_submit_for_approval(self):
        self.write({'state': 'pending_approval'})

    def action_approve_engineer(self):
        self.write({'engineer_approved': True, 'maintenance_engineer_id': self.env.user.id})

    def action_approve_site_engineer(self):
        self.write({'site_engineer_approved': True, 'site_engineer_id': self.env.user.id})

    def action_approve_pm(self):
        self.write({'pm_approved': True, 'project_manager_id': self.env.user.id})

    def action_approve_regional(self):
        self.write({'regional_approved': True, 'regional_manager_id': self.env.user.id})

    def action_final_approve(self):
        for rec in self:
            required = rec.engineer_approved and rec.site_engineer_approved and rec.pm_approved
            if rec.is_high_value:
                required = required and rec.regional_approved
            if not required:
                raise UserError(_("All required approvals must be completed before final approval.\n"
                                   "High-value work orders (above threshold) also require Regional Manager approval."))
            rec.state = 'approved'

    def action_close(self):
        for rec in self:
            rec.write({'state': 'closed'})
            rec.equipment_id.status = 'working'
            if rec.request_id:
                rec.request_id.state = 'closed'

    def action_reject(self):
        self.write({'state': 'rejected'})

    def action_cancel(self):
        self.write({'state': 'cancel'})


class ConstructionMaintenanceSpareLine(models.Model):
    _name = 'construction.maintenance.spare.line'
    _description = "Maintenance Work Order Spare Part Line"

    workorder_id = fields.Many2one('construction.maintenance.workorder', string="Work Order", ondelete='cascade')
    company_id = fields.Many2one(related='workorder_id.company_id', string="Company")
    currency_id = fields.Many2one(related='workorder_id.currency_id', string="Currency")
    product_id = fields.Many2one('product.product', string="Spare Part", required=True)
    uom_id = fields.Many2one('uom.uom', string="UOM", related='product_id.uom_id', store=True)
    qty = fields.Float(string="Qty.", default=1.0)
    available_qty = fields.Float(string="Available Qty.", compute="_compute_available_qty")
    unit_cost = fields.Monetary(string="Unit Cost")
    total_cost = fields.Monetary(string="Total Cost", compute="_compute_total_cost", store=True)
    procurement_needed = fields.Boolean(string="Needs Procurement", compute="_compute_available_qty")
    purchase_order_id = fields.Many2one('purchase.order', string="Purchase Order", readonly=True)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for rec in self:
            rec.unit_cost = rec.product_id.standard_price

    @api.depends('qty', 'unit_cost')
    def _compute_total_cost(self):
        for rec in self:
            rec.total_cost = rec.qty * rec.unit_cost

    @api.depends('product_id', 'qty')
    def _compute_available_qty(self):
        for rec in self:
            warehouse = rec.workorder_id.project_id.warehouse_id
            qty = rec.product_id.with_context(warehouse=warehouse.id).virtual_available if warehouse else \
                rec.product_id.virtual_available
            rec.available_qty = qty
            rec.procurement_needed = qty < rec.qty


class ConstructionMaintenanceLabourLine(models.Model):
    _name = 'construction.maintenance.labour.line'
    _description = "Maintenance Work Order Labour Line"

    workorder_id = fields.Many2one('construction.maintenance.workorder', string="Work Order", ondelete='cascade')
    company_id = fields.Many2one(related='workorder_id.company_id', string="Company")
    currency_id = fields.Many2one(related='workorder_id.currency_id', string="Currency")
    employee_id = fields.Many2one('hr.employee', string="Technician")
    hours = fields.Float(string="Hours", default=1.0)
    rate = fields.Monetary(string="Cost / Hour")
    cost = fields.Monetary(string="Total Cost", compute="_compute_cost", store=True)

    @api.depends('hours', 'rate')
    def _compute_cost(self):
        for rec in self:
            rec.cost = rec.hours * rec.rate
