from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class SparePartDemand(models.Model):
    _name = "spare.part.demand"
    _description = "Spare Part Demand"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    name = fields.Char(
        default="New",
        tracking=True
    )

    date = fields.Date(
        default=fields.Date.today,
        tracking=True
    )

    # equipment_id = fields.Many2one(
    #     "equipment.asset",
    #     required=True,
    #     tracking=True
    # )
    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        store=True
    )

    project_id = fields.Many2one(
        "project.project",
        related="vehicle_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch"
    )
    diagnosis_id = fields.Many2one("workshop.diagnosis")
    job_sheet_id = fields.Many2one(
        "workshop.job.sheet",
        required=True,
        tracking=True
    )

    requested_by = fields.Many2one(
        "res.users",
        default=lambda self: self.env.user
    )

    # =========================
    # LINES
    # =========================
    line_ids = fields.One2many(
        "spare.part.demand.line",
        "demand_id",
        string="Spare Parts"
    )

    total_qty = fields.Float(
        compute="_compute_totals",
        store=True
    )

    total_cost = fields.Float(
        compute="_compute_totals",
        store=True
    )

    # =========================
    # STATUS
    # =========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("approved", "Approved"),
        ("issued", "Issued"),
        ("cancel", "Cancelled")
    ], default="draft", tracking=True)

    allocation_count = fields.Integer(compute="_compute_alloc")

    def _compute_alloc(self):
        for rec in self:
            rec.allocation_count = self.env["spare.part.allocation"].search_count([
                ("demand_id", "=", rec.id)
            ])

    def action_view_allocation(self):
        return {
            "type": "ir.actions.act_window",
            "res_model": "spare.part.allocation",
            "view_mode": "tree,form",
            "domain": [("demand_id", "=", self.id)],
        }

    # =========================
    # SEQUENCE
    # =========================
    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "spare.part.demand"
                ) or "SPD"
        return super().create(valslist)

    # =========================
    # COMPUTE
    # =========================
    @api.depends("line_ids.qty", "line_ids.subtotal")
    def _compute_totals(self):
        for rec in self:
            rec.total_qty = sum(rec.line_ids.mapped("qty"))
            rec.total_cost = sum(rec.line_ids.mapped("subtotal"))

    # =========================
    # WORKFLOW
    # =========================
    def action_approve(self):
        for rec in self:
            if not rec.line_ids:
                raise ValidationError("Add at least one spare part.")
            rec.state = "approved"

    def action_issue(self):
        for rec in self:
            if rec.state != "approved":
                raise ValidationError("Only approved demand can be issued.")
            rec.state = "issued"

    def action_cancel(self):
        for rec in self:
            rec.state = "cancel"

    def action_create_allocation(self):
        allocation = self.env["spare.part.allocation"].create({
            "demand_id": self.id,
            "job_sheet_id":self.job_sheet_id.id,
            "warehouse_id": self.env["stock.warehouse"].search([], limit=1).id,
        })

        for line in self.line_ids:
            self.env["spare.part.allocation.line"].create({
                "allocation_id": allocation.id,
                "product_id": line.product_id.id,
                "qty": line.qty,
            })

        return {
            "type": "ir.actions.act_window",
            "res_model": "spare.part.allocation",
            "view_mode": "form",
            "res_id": allocation.id,
        }


# =========================================
# LINE MODEL
# =========================================
class SparePartDemandLine(models.Model):
    _name = "spare.part.demand.line"
    _description = "Spare Part Demand Line"

    demand_id = fields.Many2one(
        "spare.part.demand",
        ondelete="cascade"
    )

    product_id = fields.Many2one(
        "product.product",
        required=True
    )

    description = fields.Char()

    qty = fields.Float(default=1.0)

    price_unit = fields.Float("Price Unit")

    subtotal = fields.Float(
        compute="_compute_subtotal",
        store=True
    )

    uom_id = fields.Many2one(
        "uom.uom",
        related="product_id.uom_id",
        store=True
    )

    # AUTO PRICE
    @api.onchange("product_id")
    def _onchange_product(self):
        for rec in self:
            if rec.product_id:
                rec.price_unit = rec.product_id.standard_price
                rec.description = rec.product_id.name

    @api.depends("qty", "price_unit")
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = rec.qty * rec.price_unit