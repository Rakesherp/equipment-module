from odoo import models, fields


class AssetStatus(models.Model):
    _name = "asset.status"
    _description = "Asset Status"

    name = fields.Char(required=True)

    description = fields.Text()

class AssetMovement(models.Model):
    _name = "asset.movement"
    _description = "Asset Movement Tracking"

    equipment_id = fields.Many2one(
        "equipment.asset",
        required=True
    )

    movement_date = fields.Datetime(
        default=fields.Datetime.now
    )

    from_location = fields.Char()

    to_location = fields.Char()

    project_id = fields.Many2one(
        "project.project"
    )

    workshop_id = fields.Many2one(
        "workshop.branch"
    )

    status_id = fields.Many2one(
        "asset.status"
    )

    work_order_id = fields.Many2one(
        "workshop.work.order"
    )

    remarks = fields.Text()