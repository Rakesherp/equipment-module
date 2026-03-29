from odoo import models, fields, api
from datetime import timedelta


class AssetComplianceType(models.Model):
    _name = "asset.compliance.type"
    _description = "Compliance Type"

    name = fields.Char(required=True)

    description = fields.Text()

    validity_days = fields.Integer(
        string="Validity (Days)"
    )

class AssetCompliance(models.Model):
    _name = "asset.compliance"
    _description = "Asset Compliance Tracking"

    name = fields.Char()

    equipment_id = fields.Many2one(
        "equipment.asset",
        required=True
    )

    compliance_type_id = fields.Many2one(
        "asset.compliance.type"
    )

    issue_date = fields.Date()

    expiry_date = fields.Date()

    document = fields.Binary(
        string="Document File"
    )

    document_name = fields.Char()

    status = fields.Selection([
        ("valid", "Valid"),
        ("expiring", "Expiring Soon"),
        ("expired", "Expired")
    ], compute="_compute_status")

    alert_days = fields.Integer(
        default=30
    )

    @api.depends("expiry_date")
    def _compute_status(self):

        today = fields.Date.today()

        for rec in self:

            if rec.expiry_date:

                if rec.expiry_date < today:
                    rec.status = "expired"

                elif rec.expiry_date <= today + timedelta(days=rec.alert_days):
                    rec.status = "expiring"

                else:
                    rec.status = "valid"