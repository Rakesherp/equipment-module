from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class SparePartAllocation(models.Model):
    _name = "spare.part.allocation"
    _description = "Spare Part Allocation"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    name = fields.Char(default="New", tracking=True)

    date = fields.Date(default=fields.Date.today)

    demand_id = fields.Many2one(
        "spare.part.demand",
        required=True,
        tracking=True
    )

    # equipment_id = fields.Many2one(
    #     "equipment.asset",
    #     related="demand_id.equipment_id",
    #     store=True
    # )
    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        related="demand_id.vehicle_id",
        store=True
    )

    project_id = fields.Many2one(
        "project.project",
        related="demand_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch",
        related="demand_id.workshop_id",
        store=True
    )

    warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="Warehouse",
        required=True
    )
    job_sheet_id = fields.Many2one(
        "workshop.job.sheet",
        required=True,
        tracking=True
    )

    # =========================
    # LINES
    # =========================
    line_ids = fields.One2many(
        "spare.part.allocation.line",
        "allocation_id",
        string="Allocated Parts"
    )

    total_qty = fields.Float(
        compute="_compute_totals",
        store=True
    )

    # =========================
    # STATUS
    # =========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("allocated", "Allocated"),
        ("issued", "Issued"),
        ("cancel", "Cancelled")
    ], default="draft", tracking=True)

    # =========================
    # SEQUENCE
    # =========================
    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "spare.part.allocation"
                ) or "SPA"
        return super().create(valslist)

    # =========================
    # COMPUTE
    # =========================
    @api.depends("line_ids.qty")
    def _compute_totals(self):
        for rec in self:
            rec.total_qty = sum(rec.line_ids.mapped("qty"))

    # =========================
    # WORKFLOW
    # =========================
    def action_allocate(self):
        for rec in self:
            if not rec.line_ids:
                raise ValidationError("Add at least one product.")
            rec.state = "allocated"

    def action_issue(self):
        for rec in self:
            if rec.state != "allocated":
                raise ValidationError("Only allocated items can be issued.")
            rec._create_stock_picking()
            rec.state = "issued"

    def action_cancel(self):
        for rec in self:
            rec.state = "cancel"

    # =========================
    # STOCK INTEGRATION
    # =========================
    def _create_stock_picking(self):
        picking_type = self.env.ref("stock.picking_type_internal")

        picking = self.env["stock.picking"].create({
            "picking_type_id": picking_type.id,
            "location_id": picking_type.default_location_src_id.id,
            "location_dest_id": picking_type.default_location_dest_id.id,
            "origin": self.name,
        })

        for line in self.line_ids:
            self.env["stock.move"].create({
                "name": line.product_id.name,
                "product_id": line.product_id.id,
                "product_uom_qty": line.qty,
                "product_uom": line.product_id.uom_id.id,
                "picking_id": picking.id,
                "location_id": picking.location_id.id,
                "location_dest_id": picking.location_dest_id.id,
            })

        picking.action_confirm()
        picking.action_assign()
        picking.button_validate()

    def action_create_work_order(self):
        self.ensure_one()

        job_sheet = self.job_sheet_id

        work_order = self.env["workshop.work.order"].create({
            "job_sheet_id": job_sheet.id if hasattr(job_sheet, 'id') else False,
            "vehicle_id": self.vehicle_id.id,
            "workshop_id": self.workshop_id.id,
        })

        return {
            "type": "ir.actions.act_window",
            "res_model": "workshop.work.order",
            "view_mode": "form",
            "res_id": work_order.id,
        }


# =========================================
# LINE MODEL
# =========================================
class SparePartAllocationLine(models.Model):
    _name = "spare.part.allocation.line"
    _description = "Spare Part Allocation Line"

    allocation_id = fields.Many2one(
        "spare.part.allocation",
        ondelete="cascade"
    )

    product_id = fields.Many2one(
        "product.product",
        required=True
    )

    qty = fields.Float(default=1.0)

    uom_id = fields.Many2one(
        "uom.uom",
        related="product_id.uom_id",
        store=True
    )