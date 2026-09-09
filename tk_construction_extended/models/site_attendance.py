# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ConstructionSiteAttendance(models.Model):
    _name = 'construction.site.attendance'
    _description = "Daily Site Labour Attendance"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _rec_name = 'name'

    name = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _('New'))
    date = fields.Date(string="Date", required=True, default=fields.Date.today, tracking=True)
    site_id = fields.Many2one(
        'tk.construction.site',
        string="Site",
        readonly=True
    )
    project_id = fields.Many2one(
        'tk.construction.project',
        string="Project",
        required=True,
        tracking=True
    )
    job_sheet_id = fields.Many2one('job.costing', string="Project Phase(WBS)",
                                    domain="[('project_id', '=', project_id)]")
    job_order_id = fields.Many2one('job.order', string="Work Order",
                                    domain="[('job_sheet_id', '=', job_sheet_id)]")
    work_type_id = fields.Many2one('job.type', string="Work Type")
    supervisor_id = fields.Many2one('res.users', string="Supervisor",
                                     default=lambda self: self.env.user)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirm', 'Confirmed'),
        ('approved', 'Approved')], string="Status", default='draft', tracking=True)

    company_id = fields.Many2one('res.company', string="Company", default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency')

    line_ids = fields.One2many('construction.site.attendance.line', 'attendance_id', string="Labour Lines")
    output_qty = fields.Float(string="Output Qty. (for the day)",
                               help="Quantity of work completed on this WBS/work order for the day, "
                                    "used to compute productivity.")
    uom_id = fields.Many2one('uom.uom', string="Output UOM")

    total_manpower = fields.Integer(string="Total Manpower", compute="_compute_totals", store=True)
    total_manhours = fields.Float(string="Total Man-Hours", compute="_compute_totals", store=True)
    total_labour_cost = fields.Monetary(string="Total Labour Cost", compute="_compute_totals", store=True)
    productivity = fields.Float(string="Productivity (Output/Manday)", compute="_compute_totals", store=True,
                                 digits=(12, 3))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.site.attendance') or _('New')
        return super().create(vals_list)

    @api.onchange('project_id')
    def _onchange_project_id(self):
        for rec in self:
            rec.site_id = rec.project_id.construction_site_id.id

    @api.depends(
        'line_ids.headcount',
        'line_ids.hours',
        'line_ids.overtime_hours',
        'line_ids.total_cost',
        'output_qty'
    )
    def _compute_totals(self):
        for rec in self:
            manpower = sum(
                rec.line_ids.mapped('headcount')
            )

            manhours = sum(
                l.headcount * (l.hours + l.overtime_hours)
                for l in rec.line_ids
            )

            cost = sum(
                rec.line_ids.mapped('total_cost')
            )

            rec.total_manpower = manpower
            rec.total_manhours = manhours
            rec.total_labour_cost = cost

            rec.productivity = (
                rec.output_qty / manhours
                if manhours else 0.0
            )

    def action_confirm(self):
        for rec in self:
            if not rec.line_ids:
                raise UserError(_("Please add at least one labour line."))
            rec.state = 'confirm'

    def action_approve(self):
        self.write({'state': 'approved'})

    def action_reset_draft(self):
        self.write({'state': 'draft'})


class ConstructionSiteAttendanceLine(models.Model):
    _name = 'construction.site.attendance.line'
    _description = "Site Attendance Labour Line"

    attendance_id = fields.Many2one('construction.site.attendance', string="Attendance", ondelete='cascade')
    company_id = fields.Many2one(related='attendance_id.company_id', string="Company")
    currency_id = fields.Many2one(related='attendance_id.currency_id', string="Currency")
    labour_source = fields.Selection([
        ('own', 'Own Employee'),
        ('contract', 'Contract / Subcontract Labour')], string="Source", default='contract', required=True)
    employee_id = fields.Many2one('hr.employee', string="Employee (if own)")
    contractor_id = fields.Many2one('res.partner', string="Labour Contractor (if contract)")
    labour_category = fields.Selection([
        ('skilled', 'Skilled'),
        ('semi_skilled', 'Semi-Skilled'),
        ('unskilled', 'Unskilled'),
        ('supervisory', 'Supervisory')], string="Category", default='unskilled', required=True)
    trade = fields.Char(string="Trade", help="e.g. Mason, Carpenter, Electrician, Bar Bender")
    headcount = fields.Integer(string="Headcount", default=1)
    hours = fields.Float(string="Hours Worked", default=8.0)
    overtime_hours = fields.Float(string="OT Hours")
    wage_rate = fields.Monetary(string="Wage / Hour")
    total_cost = fields.Monetary(string="Total Cost", compute="_compute_total_cost", store=True)

    @api.depends('headcount', 'hours', 'overtime_hours', 'wage_rate')
    def _compute_total_cost(self):
        for rec in self:
            rec.total_cost = rec.headcount * (rec.hours + (rec.overtime_hours * 1.5)) * rec.wage_rate
