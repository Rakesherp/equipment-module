# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _


class ConstructionInspectionTemplate(models.Model):
    _name = 'construction.inspection.template'
    _description = "Equipment Inspection Checklist Template"

    name = fields.Char(string="Template Name", required=True)
    category_id = fields.Many2one('construction.equipment.category', string="Equipment Category")
    checklist_item_ids = fields.One2many('construction.inspection.checklist.item', 'template_id',
                                          string="Checklist Items")
    active = fields.Boolean(default=True)


class ConstructionInspectionChecklistItem(models.Model):
    _name = 'construction.inspection.checklist.item'
    _description = "Inspection Checklist Item"
    _order = 'sequence, id'

    template_id = fields.Many2one('construction.inspection.template', string="Template", ondelete='cascade')
    sequence = fields.Integer(default=10)
    name = fields.Char(string="Checkpoint", required=True, help="e.g. Engine Oil, Hydraulic Leakage, Brake")
    is_critical = fields.Boolean(string="Critical Checkpoint",
                                  help="A failure here should auto-raise a breakdown maintenance request.")


class ConstructionEquipmentInspection(models.Model):
    _name = 'construction.equipment.inspection'
    _description = "Daily Equipment Inspection"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Reference", readonly=True, copy=False, default=lambda self: _('New'))
    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, tracking=True)
    project_id = fields.Many2one('tk.construction.project', string="Sub Project",
                                  related='equipment_id.project_id', store=True)
    template_id = fields.Many2one('construction.inspection.template', string="Checklist Template")
    date = fields.Date(string="Inspection Date", default=fields.Date.today, required=True)
    inspector_id = fields.Many2one('hr.employee', string="Inspector")
    inspection_line_ids = fields.One2many('construction.equipment.inspection.line', 'inspection_id',
                                           string="Checklist Results")
    overall_result = fields.Selection([('pass', 'Pass'), ('fail', 'Fail')], compute="_compute_overall_result",
                                       store=True, string="Overall Result")
    state = fields.Selection([('draft', 'Draft'), ('done', 'Done')], default='draft', string="Status")
    maintenance_request_id = fields.Many2one('construction.maintenance.request', string="Auto Maintenance Request",
                                              readonly=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.equipment.inspection') or _('New')
        return super().create(vals_list)

    @api.onchange('equipment_id')
    def _onchange_equipment_id(self):
        for rec in self:
            template = rec.equipment_id.category_id.inspection_template_id
            rec.template_id = template.id
            if template:
                rec.inspection_line_ids = [(5, 0, 0)] + [
                    (0, 0, {'checklist_item_id': item.id}) for item in template.checklist_item_ids]

    @api.depends('inspection_line_ids.result')
    def _compute_overall_result(self):
        for rec in self:
            rec.overall_result = 'fail' if any(l.result == 'fail' for l in rec.inspection_line_ids) else 'pass'

    def action_done(self):
        for rec in self:
            rec.state = 'done'
            failed_critical = rec.inspection_line_ids.filtered(
                lambda l: l.result == 'fail' and l.checklist_item_id.is_critical)
            if failed_critical and not rec.maintenance_request_id:
                issues = "\n".join(failed_critical.mapped('checklist_item_id.name'))
                request = self.env['construction.maintenance.request'].create({
                    'equipment_id': rec.equipment_id.id,
                    'project_id': rec.equipment_id.project_id.id,
                    'request_type': 'breakdown',
                    'source': 'inspection_failure',
                    'inspection_id': rec.id,
                    'issue_description': _("Auto-created from failed daily inspection.\nFailed checkpoints:\n%s") % issues,
                    'priority': 'high',
                    'equipment_status': 'stopped',
                })
                rec.maintenance_request_id = request.id
                rec.equipment_id.status = 'breakdown'

    def action_reset_draft(self):
        self.write({'state': 'draft'})

    def action_view_work_order(self):
        return {
            'type': 'ir.actions.act_window', 'name': _('Maintenance Request'),
            'res_model': 'construction.maintenance.request', 'res_id': self.maintenance_request_id.id,
            'view_mode': 'form', 'target': 'current'
        }


class ConstructionEquipmentInspectionLine(models.Model):
    _name = 'construction.equipment.inspection.line'
    _description = "Inspection Checklist Result Line"

    inspection_id = fields.Many2one('construction.equipment.inspection', string="Inspection", ondelete='cascade')
    checklist_item_id = fields.Many2one('construction.inspection.checklist.item', string="Checkpoint", required=True)
    is_critical = fields.Boolean(related='checklist_item_id.is_critical')
    result = fields.Selection([('pass', 'Pass'), ('fail', 'Fail')], string="Result", default='pass', required=True)
    remark = fields.Char(string="Remark")
