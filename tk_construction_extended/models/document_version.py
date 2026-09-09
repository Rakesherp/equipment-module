# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ConstructionDrawingDocument(models.Model):
    _name = 'construction.drawing.document'
    _description = "Construction Drawing / Document (Version Controlled)"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    name = fields.Char(string="Document Title", required=True, tracking=True)
    doc_code = fields.Char(string="Document Code", help="e.g. ARCH-GF-PLAN-001", tracking=True)
    document_type = fields.Selection([
        ('drawing', 'Drawing'),
        ('specification', 'Specification'),
        ('permit', 'Permit / License'),
        ('contract', 'Contract'),
        ('boq', 'BOQ'),
        ('other', 'Other')], string="Type", default='drawing', required=True, tracking=True)

    site_id = fields.Many2one('tk.construction.site', string="Project")
    project_id = fields.Many2one('tk.construction.project', string="Sub Project", tracking=True)
    discipline = fields.Selection([
        ('architectural', 'Architectural'),
        ('structural', 'Structural'),
        ('mep', 'MEP'),
        ('civil', 'Civil'),
        ('landscape', 'Landscape'),
        ('other', 'Other')], string="Discipline")

    current_revision_id = fields.Many2one('construction.drawing.revision', string="Current Revision",
                                           readonly=True, copy=False)
    revision_ids = fields.One2many('construction.drawing.revision', 'document_id', string="Revision History")
    revision_count = fields.Integer(string="Revisions", compute="_compute_revision_count")
    current_status = fields.Selection(related='current_revision_id.status', string="Current Status")

    @api.depends('revision_ids')
    def _compute_revision_count(self):
        for rec in self:
            rec.revision_count = len(rec.revision_ids)

    @api.onchange('project_id')
    def _onchange_project_id(self):
        for rec in self:
            rec.site_id = rec.project_id.construction_site_id.id

    def action_view_revisions(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Revision History'),
            'res_model': 'construction.drawing.revision',
            'domain': [('document_id', '=', self.id)],
            'context': {'default_document_id': self.id},
            'view_mode': 'list,form',
            'target': 'current'
        }

    def action_new_revision(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('New Revision'),
            'res_model': 'construction.drawing.revision',
            'context': {'default_document_id': self.id},
            'view_mode': 'form',
            'target': 'new'
        }


class ConstructionDrawingRevision(models.Model):
    _name = 'construction.drawing.revision'
    _description = "Drawing / Document Revision"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'id desc'

    document_id = fields.Many2one('construction.drawing.document', string="Document", required=True,
                                   ondelete='cascade')
    revision_no = fields.Char(string="Revision No.", required=True, help="e.g. Rev A, Rev 01")
    is_current = fields.Boolean(string="Current Revision", default=False, copy=False)
    status = fields.Selection([
        ('draft', 'Draft'),
        ('for_review', 'For Review'),
        ('approved', 'Approved / IFC'),
        ('superseded', 'Superseded')], string="Status", default='draft', tracking=True)

    file = fields.Binary(string="File", attachment=True)
    file_name = fields.Char(string="File Name")
    upload_date = fields.Date(string="Upload Date", default=fields.Date.today)
    uploaded_by = fields.Many2one('res.users', string="Uploaded By", default=lambda self: self.env.user)
    approved_by = fields.Many2one('res.users', string="Approved By", readonly=True)
    approval_date = fields.Date(string="Approval Date", readonly=True)
    remarks = fields.Text(string="Revision Remarks / Change Description")

    @api.constrains('is_current', 'document_id')
    def _check_single_current(self):
        for rec in self:
            if rec.is_current:
                others = self.search([
                    ('document_id', '=', rec.document_id.id),
                    ('id', '!=', rec.id),
                    ('is_current', '=', True)])
                if others:
                    raise UserError(_("This document already has a current revision (%s). "
                                       "Approve this one to automatically supersede it.") % others[0].revision_no)

    def action_submit_review(self):
        self.write({'status': 'for_review'})

    def action_approve(self):
        for rec in self:
            previous_current = rec.document_id.revision_ids.filtered(lambda r: r.is_current and r.id != rec.id)
            previous_current.write({'status': 'superseded', 'is_current': False})
            rec.write({
                'status': 'approved',
                'is_current': True,
                'approved_by': self.env.user.id,
                'approval_date': fields.Date.today(),
            })
            rec.document_id.current_revision_id = rec.id

    def action_reset_draft(self):
        self.write({'status': 'draft', 'is_current': False})
