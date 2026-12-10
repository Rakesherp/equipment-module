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

    entry_type = fields.Selection([
        ('preventive', 'Preventive Maintenance'),
        ('breakdown', 'Breakdown / Repair'),
        ('inspection', 'Inspection'),
        ('general', 'General Workshop Job'),
    ], string='Job Type', default='general', required=True, tracking=True)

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
    maintenance_id = fields.Many2one(
        'fleet.maintenance',
        string='Fleet Maintenance',
        ondelete='set null',
        tracking=True,
        copy=False,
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
            if vals.get('maintenance_id') or vals.get('schedule_id'):
                if vals.get('entry_type', 'general') == 'general':
                    vals['entry_type'] = 'preventive'
            if not vals.get('workshop_id') and vals.get('vehicle_id'):
                vehicle = self.env['fleet.vehicle'].browse(vals['vehicle_id'])
                if vehicle.workshop_id:
                    vals['workshop_id'] = vehicle.workshop_id.id
            if vals.get('name', 'New') == 'New':
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('workshop.job.sheet')
                    or 'JOB'
                )
        records = super().create(vals_list)
        records.mapped('vehicle_id')._refresh_operational_state()
        return records

    @api.onchange('vehicle_id')
    def _onchange_vehicle_workshop(self):
        if self.vehicle_id.workshop_id:
            self.workshop_id = self.vehicle_id.workshop_id

    @api.constrains('vehicle_id', 'maintenance_id', 'schedule_id')
    def _check_maintenance_links(self):
        for rec in self:
            if rec.maintenance_id and rec.maintenance_id.vehicle_id != rec.vehicle_id:
                raise ValidationError(
                    _('The selected Fleet Maintenance belongs to another vehicle.')
                )
            if rec.schedule_id and rec.schedule_id.vehicle_ids and rec.vehicle_id not in rec.schedule_id.vehicle_ids:
                raise ValidationError(
                    _('The selected Maintenance Schedule is not assigned to this vehicle.')
                )

    # ─────────────────────────────────────────────
    # ACTIONS
    # ─────────────────────────────────────────────

    def action_create_diagnosis(self):
        self.ensure_one()
        if not (self.env.user.has_group('workshop_management.group_workshop_user')
                or self.env.user.has_group('workshop_management.group_workshop_technician')
                or self.env.user.has_group('workshop_management.group_workshop_manager')):
            raise ValidationError(_('You do not have permission to create a diagnosis.'))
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
            'view_mode': 'kanban,list,form',
            'domain': [('job_sheet_id', '=', self.id)],
        }

    def action_view_workorder(self):
        return {
            'name': _('Work Orders'),
            'type': 'ir.actions.act_window',
            'res_model': 'workshop.work.order',
            'view_mode': 'kanban,list,form',
            'domain': [('job_sheet_id', '=', self.id)],
        }

    def _require_approved_diagnosis(self):
        self.ensure_one()
        if not self.diagnosis_ids.filtered(lambda diagnosis: diagnosis.state == 'approved'):
            raise ValidationError(_(
                'Approve the diagnosis before moving job sheet %s forward.',
                self.name,
            ))

    def action_approve(self):
        if not self.env.user.has_group('workshop_management.group_workshop_manager'):
            raise ValidationError(_('Only a Workshop Manager can approve a Job Sheet.'))
        for rec in self:
            if rec.state != 'diagnosis':
                raise ValidationError(_('Only diagnosis-stage job sheets can be approved.'))
            rec._require_approved_diagnosis()
            rec.state = 'approved'

    def action_done(self):
        """Complete a workshop job, with or without Fleet Maintenance."""
        if not (self.env.user.has_group('workshop_management.group_workshop_technician')
                or self.env.user.has_group('workshop_management.group_workshop_manager')):
            raise ValidationError(_('Only a Workshop Technician or Manager can complete a Job Sheet.'))

        for rec in self:
            if rec.state != 'approved':
                raise ValidationError(_('Only approved Job Sheets can be completed.'))
            rec._require_approved_diagnosis()

            done_orders = rec.work_order_ids.filtered(lambda order: order.state == 'done')
            if not done_orders:
                raise ValidationError(_(
                    'Complete a work order before completing job sheet %s.',
                    rec.name,
                ))
            open_orders = rec.work_order_ids.filtered(
                lambda order: order.state not in ('done', 'cancel')
            )
            if open_orders:
                raise ValidationError(_(
                    'Complete or cancel every open work order before completing the job sheet. Still open: %s',
                    ', '.join(open_orders.mapped('display_name')),
                ))

            if rec.current_odometer:
                if rec.current_odometer > (rec.vehicle_id.odometer or 0):
                    rec.vehicle_id.sudo().write({
                        'odometer': rec.current_odometer,
                        'odometer_date': rec.date or fields.Date.today(),
                    })

                if rec.maintenance_id and rec.current_odometer > rec.maintenance_id.odometer:
                    rec.maintenance_id.write({'odometer': rec.current_odometer})

            rec.state = 'done'
            maintenance = rec.maintenance_id
            if (
                maintenance
                and maintenance.state in ('scheduled', 'in_progress')
                and not self.env.context.get('skip_maintenance_sync')
            ):
                maintenance.sudo().with_context(
                    skip_job_sync=True
                ).action_complete_maintenance()
                rec.message_post(body=_(
                    'Workshop job completed. Fleet maintenance %s was completed and its schedule was moved forward.',
                    maintenance.display_name,
                ))
            elif maintenance:
                rec.message_post(body=_(
                    'Workshop job completed. Linked fleet maintenance %s is already %s.',
                    maintenance.display_name,
                    maintenance.state,
                ))
            else:
                rec.message_post(body=_(
                    'Workshop job completed. No fleet maintenance order was linked to this job.'
                ))
            if rec.vehicle_id:
                rec.vehicle_id._refresh_operational_state()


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
