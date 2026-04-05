from odoo import models, fields, api
from odoo.exceptions import ValidationError


class WorkshopDiagnosis(models.Model):
    _name = "workshop.diagnosis"
    _description = "Workshop Diagnosis"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    name = fields.Char(
        string="Diagnosis Reference",
        default="New",
        tracking=True
    )

    date = fields.Date(
        default=fields.Date.today,
        tracking=True
    )

    job_sheet_id = fields.Many2one(
        "workshop.job.sheet",
        required=True,
        tracking=True
    )

    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        related="job_sheet_id.vehicle_id",
        store=True
    )

    project_id = fields.Many2one(
        "project.project",
        related="job_sheet_id.project_id",
        store=True
    )

    technician_id = fields.Many2one(
        "hr.employee",
        string="Diagnosed By"
    )

    # =========================
    # DIAGNOSIS DETAILS
    # =========================
    issue_description = fields.Text(
        related="job_sheet_id.issue_description",
        store=True
    )

    root_cause = fields.Text(
        string="Root Cause"
    )

    recommended_action = fields.Text(
        string="Recommended Action"
    )

    priority = fields.Selection([
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
        ("critical", "Critical"),
    ], default="medium", tracking=True)

    # =========================
    # PARTS REQUIRED
    # =========================
    line_ids = fields.One2many(
        "workshop.diagnosis.line",
        "diagnosis_id",
        string="Required Parts"
    )

    total_parts = fields.Integer(
        compute="_compute_total_parts",
        store=True
    )

    # =========================
    # STATUS
    # =========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("confirmed", "Confirmed"),
        ("approved", "Approved"),
        ("rejected", "Rejected"),
    ], default="draft", tracking=True)

    spare_demand_count = fields.Integer(compute="_compute_spare_demand")

    def _compute_spare_demand(self):
        for rec in self:
            rec.spare_demand_count = self.env["spare.part.demand"].search_count([
                ("diagnosis_id", "=", rec.id)
            ])

    def action_view_spare_demand(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "spare.part.demand",
            "view_mode": "tree,form",
            "domain": [("diagnosis_id", "=", self.id)],
        }

    # =========================
    # SEQUENCE
    # =========================
    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "workshop.diagnosis"
                ) or "DIA"
        return super().create(valslist)

    # =========================
    # COMPUTE
    # =========================
    @api.depends("line_ids")
    def _compute_total_parts(self):
        for rec in self:
            rec.total_parts = len(rec.line_ids)

    # =========================
    # WORKFLOW
    # =========================
    def action_confirm(self):
        for rec in self:
            if not rec.root_cause:
                raise ValidationError("Please enter root cause.")
            rec.state = "confirmed"

    def action_approve(self):
        for rec in self:
            rec.state = "approved"

    def action_reject(self):
        for rec in self:
            rec.state = "rejected"

    def action_reset(self):
        for rec in self:
            rec.state = "draft"

    # =========================
    # ACTION → CREATE DEMAND
    # =========================
    def action_create_spare_demand(self):
        for rec in self:
            if not rec.line_ids:
                raise ValidationError("No spare parts defined.")

            demand = self.env["spare.part.demand"].create({
                "vehicle_id": rec.vehicle_id.id,
                "project_id": rec.project_id.id,
                "workshop_id": rec.job_sheet_id.workshop_id.id,
                "diagnosis_id": rec.id,
                "job_sheet_id": rec.job_sheet_id.id,
            })

            for line in rec.line_ids:
                self.env["spare.part.demand.line"].create({
                    "demand_id": demand.id,
                    "product_id": line.product_id.id,
                    "qty": line.qty,
                })

            return {
                "type": "ir.actions.act_window",
                "res_model": "spare.part.demand",
                "view_mode": "form",
                "res_id": demand.id,
            }


# =========================================
# DIAGNOSIS LINE
# =========================================
class WorkshopDiagnosisLine(models.Model):
    _name = "workshop.diagnosis.line"
    _description = "Diagnosis Line"

    diagnosis_id = fields.Many2one(
        "workshop.diagnosis",
        ondelete="cascade"
    )

    product_id = fields.Many2one(
        "product.product",
        required=True
    )

    description = fields.Char()

    qty = fields.Float(default=1.0)

    uom_id = fields.Many2one(
        "uom.uom",
        related="product_id.uom_id",
        store=True
    )

    @api.onchange("product_id")
    def _onchange_product(self):
        for rec in self:
            if rec.product_id:
                rec.description = rec.product_id.name