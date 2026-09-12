# -*- coding: utf-8 -*-
from odoo import models, fields, api
from odoo.exceptions import ValidationError


class WorkshopDiagnosis(models.Model):
    _name = "workshop.diagnosis"
    _description = "Workshop Diagnosis"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char(
        string="Diagnosis Reference", default="New", tracking=True)
    date = fields.Date(default=fields.Date.today, tracking=True)
    job_sheet_id = fields.Many2one(
        "workshop.job.sheet", required=True, tracking=True)
    vehicle_id = fields.Many2one(
        "fleet.vehicle", related="job_sheet_id.vehicle_id", store=True)
    project_id = fields.Many2one(
        "project.project", related="job_sheet_id.project_id", store=True)
    technician_id = fields.Many2one("hr.employee", string="Diagnosed By")

    issue_description = fields.Text(
        related="job_sheet_id.issue_description", store=True)
    root_cause = fields.Text(string="Root Cause")
    recommended_action = fields.Text(string="Recommended Action")
    priority = fields.Selection([
        ("low", "Low"), ("medium", "Medium"),
        ("high", "High"), ("critical", "Critical"),
    ], default="medium", tracking=True)

    line_ids = fields.One2many(
        "workshop.diagnosis.line", "diagnosis_id", string="Required Parts")
    total_parts = fields.Integer(compute="_compute_total_parts", store=True)

    state = fields.Selection([
        ("draft", "Draft"), ("confirmed", "Confirmed"),
        ("approved", "Approved"), ("rejected", "Rejected"),
    ], default="draft", tracking=True)

    spare_demand_count = fields.Integer(compute="_compute_spare_demand")
    spare_demand_id = fields.Many2one(
        "spare.part.demand", string="Spare Part Demand", readonly=True, copy=False
    )

    def _compute_spare_demand(self):
        for rec in self:
            rec.spare_demand_count = self.env["spare.part.demand"].search_count([
                ("diagnosis_id", "=", rec.id)
            ])

    # FIX 1: view_mode was "tree,form" — Odoo 18 requires "list,form"
    def action_view_spare_demand(self):
        return {
            "type": "ir.actions.act_window",
            "name": "Spare Part Demands",
            "res_model": "spare.part.demand",
            "view_mode": "list,form",          # FIXED: was "tree,form"
            "domain": [("diagnosis_id", "=", self.id)],
            "context": {"default_diagnosis_id": self.id},
        }

    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "workshop.diagnosis") or "DIA"
        return super().create(valslist)

    @api.depends("line_ids")
    def _compute_total_parts(self):
        for rec in self:
            rec.total_parts = len(rec.line_ids)

    def action_confirm(self):
        for rec in self:
            if not rec.root_cause:
                raise ValidationError("Please enter root cause.")
            rec.state = "confirmed"

    def action_approve(self):
        if not self.env.user.has_group('workshop_management.group_workshop_manager'):
            raise ValidationError('Only a Workshop Manager can approve a diagnosis.')
        for rec in self:
            rec.state = "approved"

    def action_reject(self):
        for rec in self:
            rec.state = "rejected"

    def action_reset(self):
        for rec in self:
            rec.state = "draft"

    # FIX 2: copy price_unit from diagnosis.line → demand.line
    def action_create_spare_demand(self):
        if not (self.env.user.has_group('workshop_management.group_spare_demand_user')
                or self.env.user.has_group('workshop_management.group_workshop_manager')):
            raise ValidationError('You do not have permission to create a Spare Part Demand.')
        for rec in self:
            if not rec.line_ids:
                raise ValidationError("No spare parts defined.")
            if rec.spare_demand_id:
                raise ValidationError(
                    "A Spare Part Demand has already been created for this diagnosis: %s"
                    % rec.spare_demand_id.display_name
                )

            demand = self.env["spare.part.demand"].create({
                "vehicle_id": rec.vehicle_id.id,
                "project_id": rec.project_id.id,
                "workshop_id": rec.job_sheet_id.workshop_id.id,
                "diagnosis_id": rec.id,
                "job_sheet_id": rec.job_sheet_id.id,
            })

            rec.spare_demand_id = demand.id

            for line in rec.line_ids:
                # FIX 2: pass price_unit from diagnosis line
                # (diagnosis.line now has price_unit field)
                self.env["spare.part.demand.line"].create({
                    "demand_id": demand.id,
                    "product_id": line.product_id.id,
                    "description": line.description or line.product_id.name,
                    "qty": line.qty,
                    "price_unit": line.price_unit,   # FIXED: was not passed
                })

            return {
                "type": "ir.actions.act_window",
                "res_model": "spare.part.demand",
                "view_mode": "form",
                "res_id": demand.id,
            }


class WorkshopDiagnosisLine(models.Model):
    _name = "workshop.diagnosis.line"
    _description = "Diagnosis Line"

    diagnosis_id = fields.Many2one("workshop.diagnosis", ondelete="cascade")
    product_id = fields.Many2one("product.product", required=True)
    description = fields.Char()
    qty = fields.Float(default=1.0)

    # FIX 2: added price_unit field so it can be edited and carried forward
    price_unit = fields.Float(
        string="Unit Cost",
        digits="Product Price",
        help="Auto-filled from product cost. Carried to Spare Demand.",
    )

    uom_id = fields.Many2one(
        "uom.uom", related="product_id.uom_id", store=True)

    @api.onchange("product_id")
    def _onchange_product(self):
        for rec in self:
            if rec.product_id:
                rec.description = rec.product_id.name
                # FIX 2: auto-fill price from product
                rec.price_unit = rec.product_id.standard_price or 0.0