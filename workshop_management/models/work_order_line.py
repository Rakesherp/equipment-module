from odoo import models, fields, api


class WorkshopWorkOrderLine(models.Model):
    _name = "workshop.work.order.line"
    _description = "Work Order Line"

    # =========================
    # RELATION
    # =========================
    work_order_id = fields.Many2one(
        "workshop.work.order",
        ondelete="cascade"
    )

    # =========================
    # PRODUCT
    # =========================
    product_id = fields.Many2one(
        "product.product",
        required=True
    )

    description = fields.Char()

    # =========================
    # QTY & PRICE
    # =========================
    qty = fields.Float(default=1.0)

    price_unit = fields.Float()

    subtotal = fields.Float(
        compute="_compute_subtotal",
        store=True
    )

    # =========================
    # UOM
    # =========================
    uom_id = fields.Many2one(
        "uom.uom",
        related="product_id.uom_id",
        store=True
    )

    # =========================
    # AUTO PRICE
    # =========================
    @api.onchange("product_id")
    def _onchange_product(self):
        for rec in self:
            if rec.product_id:
                rec.price_unit = rec.product_id.standard_price
                rec.description = rec.product_id.name

    # =========================
    # COMPUTE
    # =========================
    @api.depends("qty", "price_unit")
    def _compute_subtotal(self):
        for rec in self:
            rec.subtotal = rec.qty * rec.price_unit