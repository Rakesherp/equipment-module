# from odoo import models, fields
#
#
# class AssetSubAssemblyType(models.Model):
#     _name = "asset.subassembly.type"
#     _description = "Sub Assembly Type"
#
#     name = fields.Char(required=True)
#
#     description = fields.Text()
#
# class AssetSubAssembly(models.Model):
#     _name = "asset.subassembly"
#     _description = "Asset Sub Assembly"
#
#     name = fields.Char(required=True)
#
#     type_id = fields.Many2one(
#         "asset.subassembly.type"
#     )
#
#     serial_number = fields.Char()
#
#     manufacturer = fields.Char()
#
#     purchase_date = fields.Date()
#
#     current_equipment_id = fields.Many2one(
#         "fleet.vehicle",
#         string="Installed On Equipment"
#     )
#
#     install_date = fields.Date()
#
#     status = fields.Selection([
#         ("active", "Active"),
#         ("removed", "Removed"),
#         ("scrap", "Scrap")
#     ], default="active")
#
#     running_hours = fields.Float()
#
#     history_ids = fields.One2many(
#         "asset.subassembly.history",
#         "subassembly_id"
#     )
#
# class AssetSubAssemblyHistory(models.Model):
#     _name = "asset.subassembly.history"
#     _description = "Sub Assembly History"
#
#     subassembly_id = fields.Many2one(
#         "asset.subassembly"
#     )
#
#     equipment_id = fields.Many2one(
#             "fleet.vehicle",
#             required=True
#         )
#
#     install_date = fields.Date()
#
#     removal_date = fields.Date()
#
#     start_hour = fields.Float()
#
#     end_hour = fields.Float()
#
#     remarks = fields.Text()