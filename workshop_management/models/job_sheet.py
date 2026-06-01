# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class WorkshopJobSheet(models.Model):
    _name = "workshop.job.sheet"
    _description = "Workshop Job Sheet"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # ─────────────────────────────────────────────
    # BASIC
    # ─────────────────────────────────────────────
    name = fields.Char(default='New', tracking=True)
    date = fields.Date(default=fields.Date.today)

    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Vehicle',
        required=True,
        ondelete='cascade',
        tracking=True,
    )
    technician_id = fields.Many2one('hr.employee', string='Technician')

    # ─────────────────────────────────────────────
    # AUTO FROM VEHICLE
    # ─────────────────────────────────────────────
    project_id = fields.Many2one(
        'project.project',
        related='vehicle_id.project_id',
        store=True,
    )
    workshop_id = fields.Many2one(
        'workshop.branch',
        required=True,
        tracking=True,
        store=True,
    )
    asset_type = fields.Selection(
        related='vehicle_id.asset_type',
        store=True,
    )

    # ─────────────────────────────────────────────
    # ODOMETER
    # ─────────────────────────────────────────────
    last_odometer = fields.Float(
        related='vehicle_id.odometer',
        store=True,
        string='Last Odometer (km)',
    )
    current_odometer = fields.Float(string='Current Odometer (km)')

    # ─────────────────────────────────────────────
    # COMPLAINT
    # ─────────────────────────────────────────────
    complaint = fields.Text(required=True)
    issue_description = fields.Text(store=True)

    # ─────────────────────────────────────────────
    # CHECKLIST
    # ─────────────────────────────────────────────
    checklist_ids = fields.One2many('job.checklist', 'job_id')

    # ─────────────────────────────────────────────
    # RELATIONS
    # ─────────────────────────────────────────────
    diagnosis_ids = fields.One2many('workshop.diagnosis', 'job_sheet_id')
    work_order_ids = fields.One2many('workshop.work.order', 'job_sheet_id')
    diagnosis_count = fields.Integer(compute='_compute_counts')
    workorder_count = fields.Integer(compute='_compute_counts')

    # ─────────────────────────────────────────────
    # ATTACHMENTS
    # ─────────────────────────────────────────────
    attachment_ids = fields.Many2many(
        'ir.attachment',
        string='Images',
        help='Upload vehicle images / damage photos',
    )

    # ─────────────────────────────────────────────
    # MAINTENANCE SCHEDULE LINK
    # ─────────────────────────────────────────────
    schedule_id = fields.Many2one(
        'fleet.maintenance.schedule',
        string='Maintenance Schedule',
        ondelete='set null',
    )

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    state = fields.Selection([
        ('draft', 'Draft'),
        ('diagnosis', 'Diagnosis'),
        ('approved', 'Approved'),
        ('done', 'Done'),
    ], default='draft', tracking=True)

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    def _compute_counts(self):
        for rec in self:
            rec.diagnosis_count = len(rec.diagnosis_ids)
            rec.workorder_count = len(rec.work_order_ids)

    # ─────────────────────────────────────────────
    # SEQUENCE
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('workshop.job.sheet')
                    or 'JOB'
                )
        return super().create(vals_list)

    # ─────────────────────────────────────────────
    # ACTIONS
    # ─────────────────────────────────────────────

    def action_create_diagnosis(self):
        self.ensure_one()
        if not self.checklist_ids:
            raise ValidationError(
                _('Please complete the checklist before creating a diagnosis.')
            )
        diagnosis = self.env['workshop.diagnosis'].create({
            'job_sheet_id': self.id,
            'technician_id': self.technician_id.id if self.technician_id else False,
        })
        self.state = 'diagnosis'
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.diagnosis',
            'view_mode': 'form',
            'res_id': diagnosis.id,
        }

    def action_view_diagnosis(self):
        return {
            'name': _('Diagnosis'),
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.diagnosis',
            'view_mode': 'list,form',
            'domain': [('job_sheet_id', '=', self.id)],
        }

    def action_view_workorder(self):
        return {
            'name': _('Work Orders'),
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.work.order',
            'view_mode': 'list,form',
            'domain': [('job_sheet_id', '=', self.id)],
        }

    def action_approve(self):
        for rec in self:
            if rec.state != 'diagnosis':
                raise ValidationError(_('Only diagnosis-stage job sheets can be approved.'))
            rec.state = 'approved'

    def action_done(self):
        """
        FIXED: original used rec.equipment_id.odometer which does not exist.
        Corrected to rec.vehicle_id.odometer via the fleet.vehicle write().
        """
        for rec in self:
            if rec.current_odometer:
                # Only update if current_odometer > vehicle's last known odometer
                if rec.current_odometer > (rec.vehicle_id.odometer or 0):
                    rec.vehicle_id.sudo().write({
                        'odometer': rec.current_odometer,
                        'odometer_date': rec.date or fields.Date.today(),
                    })
            rec.state = 'done'


# ─────────────────────────────────────────────
# CHECKLIST
# ─────────────────────────────────────────────

class JobChecklist(models.Model):
    _name = "job.checklist"
    _description = "Job Sheet Checklist"

    job_id = fields.Many2one('workshop.job.sheet', ondelete='cascade')
    name = fields.Char(required=True, string='Check Item')
    status = fields.Selection([
        ('ok', 'OK'),
        ('not_ok', 'Not OK'),
    ], string='Status')
