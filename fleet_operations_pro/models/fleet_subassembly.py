from odoo import models, fields, api
from odoo.exceptions import ValidationError


class FleetSubAssemblyType(models.Model):
    _name = "fleet.subassembly.type"
    _description = "Sub Assembly Type"

    name = fields.Char(required=True)
    description = fields.Text()

    is_position_required = fields.Boolean(
        string="Requires Position"
    )

class FleetManufacturer(models.Model):
    _name = "fleet.manufacturer"
    _description = "Manufacturer"

    name = fields.Char(required=True)
    code = fields.Char()
    active = fields.Boolean(default=True)


class FleetSubAssembly(models.Model):
    _name = "fleet.subassembly"
    _description = "Fleet Sub Assembly"

    name = fields.Char(compute="_compute_name",store=True)

    type_id = fields.Many2one("fleet.subassembly.type")
    is_position_required = fields.Boolean(
        related="type_id.is_position_required",
        store=True
    )

    position = fields.Selection([
        ('front_left', 'Front Left'),
        ('front_right', 'Front Right'),
        ('rear_left', 'Rear Left'),
        ('rear_right', 'Rear Right'),
    ], string="Position")

    serial_number = fields.Char(required=True, copy=False)

    #manufacturer = fields.Char()
    manufacturer_id = fields.Many2one(
        "fleet.manufacturer",
        string="Manufacturer"
    )
    purchase_date = fields.Date()

    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        string="Installed On Vehicle"
    )

    install_date = fields.Date()

    location = fields.Selection([
        ('vehicle', 'Installed in Vehicle'),
        ('workshop', 'Workshop'),
        ('scrap', 'Scrap')
    ], default='workshop')

    status = fields.Selection([
        ("active", "Active"),
        ("removed", "Removed"),
        ("scrap", "Scrap")
    ], default="active")

    history_ids = fields.One2many(
        "fleet.subassembly.history",
        "subassembly_id"
    )

    _sql_constraints = [
        ('serial_unique', 'unique(serial_number)', 'Serial number must be unique!')
    ]

    @api.depends('type_id', 'serial_number')
    def _compute_name(self):
        for rec in self:
            if rec.type_id and rec.serial_number:
                rec.name = f"{rec.type_id.name} - {rec.serial_number}"
            else:
                rec.name = rec.serial_number or "New"

    @api.constrains('position', 'type_id', 'location')
    def _check_position(self):
        for rec in self:
            if (
                    rec.type_id.is_position_required
                    and rec.location == 'vehicle'
                    and not rec.position
            ):
                raise ValidationError("Position is required when installed on vehicle.")

    # =========================
    # ACTIONS
    # =========================
    def action_install(self):
        for rec in self:
            if not rec.vehicle_id:
                raise ValidationError("Select vehicle before install.")

            rec.write({
                'install_date': fields.Date.today(),
                'status': 'active',
                'location': 'vehicle'
            })

            self.env['fleet.subassembly.history'].create({
                'subassembly_id': rec.id,
                'vehicle_id': rec.vehicle_id.id,
                'install_date': fields.Date.today(),
                'position': rec.position,
            })

    def action_remove(self):
        for rec in self:
            last_history = rec.history_ids.sorted('id')[-1:]

            if last_history:
                last_history.write({
                    'removal_date': fields.Date.today(),
                })

            rec.write({
                'location': 'workshop',
                'vehicle_id': False,
                'status': 'removed',
                'position': False
            })


class FleetSubAssemblyHistory(models.Model):
    _name = "fleet.subassembly.history"
    _description = "Sub Assembly History"

    subassembly_id = fields.Many2one("fleet.subassembly")

    vehicle_id = fields.Many2one(
        "fleet.vehicle",
        required=True
    )

    position = fields.Selection([
        ('front_left', 'Front Left'),
        ('front_right', 'Front Right'),
        ('rear_left', 'Rear Left'),
        ('rear_right', 'Rear Right'),
    ])

    install_date = fields.Date()
    removal_date = fields.Date()

    start_odometer = fields.Float()
    end_odometer = fields.Float()

    wear_percentage = fields.Float()
    remarks = fields.Text()