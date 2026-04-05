from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


class WorkshopWorkOrder(models.Model):
    _name = "workshop.work.order"
    _description = "Workshop Work Order"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    # =========================
    # BASIC INFO
    # =========================
    name = fields.Char(
        string="Work Order",
        default="New",
        tracking=True
    )

    job_sheet_id = fields.Many2one(
        "workshop.job.sheet",
        required=True,
        tracking=True
    )

    # equipment_id = fields.Many2one(
    #     "equipment.asset",
    #     required=True,
    #     tracking=True
    # )
    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        required=True,
        tracking=True
    )

    project_id = fields.Many2one(
        "project.project",
        related="vehicle_id.project_id",
        store=True
    )

    workshop_id = fields.Many2one(
        "workshop.branch"
    )

    technician_id = fields.Many2one(
        "hr.employee",
        tracking=True
    )

    # =========================
    # DATE
    # =========================
    start_date = fields.Datetime()
    end_date = fields.Datetime()

    # =========================
    # STATUS
    # =========================
    state = fields.Selection([
        ("draft", "Draft"),
        ("in_progress", "In Progress"),
        ("done", "Done"),
        ("cancel", "Cancelled")
    ], default="draft", tracking=True)

    # =========================
    # MATERIALS
    # =========================
    line_ids = fields.One2many(
        "workshop.work.order.line",
        "work_order_id",
        string="Materials"
    )

    # =========================
    # COSTING
    # =========================
    total_material_cost = fields.Float(
        compute="_compute_total_cost",
        store=True
    )

    total_qty = fields.Float(
        compute="_compute_total_cost",
        store=True
    )

    # =========================
    # STOCK
    # =========================
    picking_id = fields.Many2one("stock.picking")

    # =========================
    # SEQUENCE
    # =========================
    @api.model_create_multi
    def create(self, valslist):
        for vals in valslist:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "workshop.work.order"
                ) or "WO"
        return super().create(valslist)

    # =========================
    # COMPUTE COST
    # =========================
    @api.depends("line_ids.subtotal", "line_ids.qty")
    def _compute_total_cost(self):
        for rec in self:
            rec.total_material_cost = sum(rec.line_ids.mapped("subtotal"))
            rec.total_qty = sum(rec.line_ids.mapped("qty"))

    # =========================
    # WORKFLOW ACTIONS
    # =========================
    def action_start(self):
        for rec in self:
            rec.state = "in_progress"
            rec.start_date = fields.Datetime.now()

    def action_complete(self):
        for rec in self:
            if not rec.line_ids:
                raise ValidationError("Add materials before completing.")

            # rec._create_stock_move()
            rec.state = "done"
            rec.end_date = fields.Datetime.now()

    def action_cancel(self):
        for rec in self:
            rec.state = "cancel"

    # =========================
    # STOCK INTEGRATION
    # =========================
    # def _create_stock_move(self):
    #     picking_type = self.env.ref("stock.picking_type_internal")
    #
    #     picking = self.env["stock.picking"].create({
    #         "picking_type_id": picking_type.id,
    #         "location_id": picking_type.default_location_src_id.id,
    #         "location_dest_id": picking_type.default_location_dest_id.id,
    #         "origin": self.name,
    #     })
    #
    #     for line in self.line_ids:
    #         self.env["stock.move"].create({
    #             "name": line.product_id.name,
    #             "product_id": line.product_id.id,
    #             "product_uom_qty": line.qty,
    #             "product_uom": line.product_id.uom_id.id,
    #             "picking_id": picking.id,
    #             "location_id": picking.location_id.id,
    #             "location_dest_id": picking.location_dest_id.id,
    #         })
    #
    #     picking.action_confirm()
    #     picking.action_assign()
    #     picking.button_validate()
    #
    #     self.picking_id = picking.id

    # =========================
    # VALIDATIONS
    # =========================
    @api.constrains("end_date", "start_date")
    def _check_dates(self):
        for rec in self:
            if rec.end_date and rec.start_date:
                if rec.end_date < rec.start_date:
                    raise ValidationError("End date cannot be before start date.")

# from odoo import models, fields
#
# class WorkshopWorkOrder(models.Model):
#     _name = "workshop.work.order"
#     _description = "Workshop Work Order"
#
#     name = fields.Char(default="New")
#
#     job_sheet_id = fields.Many2one("workshop.job.sheet")
#
#     start_date = fields.Datetime()
#     end_date = fields.Datetime()
#
#     technician_id = fields.Many2one("res.users")
#
#     state = fields.Selection([
#         ("pending", "Pending"),
#         ("progress", "In Progress"),
#         ("done", "Done"),
#     ], default="pending")
#
#     part_lines = fields.One2many(
#         "workshop.work.order.line",
#         "work_order_id"
#     )
#
# class WorkshopWorkOrderLine(models.Model):
#     _name = "workshop.work.order.line"
#
#     work_order_id = fields.Many2one("workshop.work.order")
#
#     product_id = fields.Many2one("product.product")
#     quantity = fields.Float()
#
#     def action_consume(self):
#
#         picking = self.env["stock.picking"].create({
#             "picking_type_id": self.env.ref("stock.picking_type_internal").id
#         })
#
#         self.env["stock.move"].create({
#             "name": self.product_id.name,
#             "product_id": self.product_id.id,
#             "product_uom_qty": self.quantity,
#             "picking_id": picking.id,
#         })