from odoo import fields, models


class FleetLogSheet(models.Model):
    _inherit = "fleet.log.sheet"

    shift = fields.Char(
        string="Shift",
        help="Shift information, for example Shift A, Shift B or Night.",
    )

    defect_code = fields.Char(
        string="Defect Code",
        help="Defect or breakdown code recorded during the log sheet.",
    )

    task_scs = fields.Char(
        string="Task / SCS",
        help="Task performed or Service Checksheet (SCS) reference.",
    )