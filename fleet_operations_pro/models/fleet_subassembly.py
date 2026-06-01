# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError


# ─────────────────────────────────────────────────────────────────────────────
# SUPPORTING MODELS (unchanged)
# ─────────────────────────────────────────────────────────────────────────────

class FleetSubAssemblyType(models.Model):
    _name = "fleet.subassembly.type"
    _description = "Sub Assembly Type"

    name = fields.Char(required=True)
    description = fields.Text()
    is_position_required = fields.Boolean(string="Requires Position")


class FleetManufacturer(models.Model):
    _name = "fleet.manufacturer"
    _description = "Manufacturer"

    name = fields.Char(required=True)
    code = fields.Char()
    active = fields.Boolean(default=True)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN MODEL
# ─────────────────────────────────────────────────────────────────────────────

class FleetSubAssembly(models.Model):
    _name = "fleet.subassembly"
    _description = "Fleet Sub Assembly"
    _inherit = ["mail.thread", "mail.activity.mixin"]

    name = fields.Char(compute="_compute_name", store=True)

    type_id = fields.Many2one("fleet.subassembly.type", tracking=True)
    is_position_required = fields.Boolean(
        related="type_id.is_position_required", store=True
    )
    position = fields.Selection([
        ('front_left',  'Front Left'),
        ('front_right', 'Front Right'),
        ('rear_left',   'Rear Left'),
        ('rear_right',  'Rear Right'),
    ], string="Position", tracking=True)

    serial_number = fields.Char(required=True, copy=False, tracking=True)
    manufacturer_id = fields.Many2one("fleet.manufacturer", string="Manufacturer")
    purchase_date = fields.Date()

    vehicle_id = fields.Many2one(
        "fleet.vehicle", string="Installed On Vehicle", tracking=True,
    )
    install_date = fields.Date(tracking=True)

    location = fields.Selection([
        ('vehicle',  'Installed in Vehicle'),
        ('workshop', 'Workshop'),
        ('scrap',    'Scrap'),
    ], default='workshop', tracking=True)

    status = fields.Selection([
        ("active",  "Active"),
        ("removed", "Removed"),
        ("scrap",   "Scrap"),
    ], default="active", tracking=True)

    history_ids = fields.One2many(
        "fleet.subassembly.history", "subassembly_id", string="History",
    )
    history_count = fields.Integer(compute='_compute_history_count')

    _sql_constraints = [
        ('serial_unique', 'unique(serial_number)', 'Serial number must be unique!')
    ]

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('type_id', 'serial_number')
    def _compute_name(self):
        for rec in self:
            if rec.type_id and rec.serial_number:
                rec.name = f"{rec.type_id.name} - {rec.serial_number}"
            else:
                rec.name = rec.serial_number or "New"

    def _compute_history_count(self):
        for rec in self:
            rec.history_count = len(rec.history_ids)

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('position', 'type_id', 'location')
    def _check_position(self):
        for rec in self:
            if (rec.type_id.is_position_required
                    and rec.location == 'vehicle'
                    and not rec.position):
                raise ValidationError(
                    _("Position is required when installed on vehicle.")
                )

    # ─────────────────────────────────────────────
    # HELPERS — read primary odometer from vehicle
    # ─────────────────────────────────────────────

    def _get_primary_odometer(self, vehicle_id):
        """
        Returns the primary fleet.asset.odometer record for the vehicle.
        Falls back to the first available meter if no primary is set.
        Returns a recordset (may be empty).
        """
        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', vehicle_id),
            ('is_primary', '=', True),
        ], limit=1)
        if not meter:
            meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', vehicle_id),
            ], limit=1)
        return meter

    # ─────────────────────────────────────────────
    # INSTALL
    # ─────────────────────────────────────────────

    def action_install(self):
        for rec in self:
            if not rec.vehicle_id:
                raise ValidationError(_("Select a vehicle before installing."))

            # Get current primary meter reading for start_odometer
            meter = rec._get_primary_odometer(rec.vehicle_id.id)
            start_odo = meter.current_value if meter else rec.vehicle_id.odometer or 0.0

            rec.write({
                'install_date': fields.Date.today(),
                'status': 'active',
                'location': 'vehicle',
            })

            self.env['fleet.subassembly.history'].create({
                'subassembly_id': rec.id,
                'vehicle_id': rec.vehicle_id.id,
                'install_date': fields.Date.today(),
                'position': rec.position,
                # AUTO-FILLED from primary fleet.asset.odometer
                'start_odometer': start_odo,
                'odometer_type_id': meter.odometer_type_id.id if meter else False,
                'odometer_uom': meter.uom if meter else False,
                'is_api_driven': meter.is_api_driven if meter else False,
                'is_primary': meter.is_primary if meter else False,
            })

            rec.message_post(
                body=_('Installed on vehicle %s. Start odometer: %s')
                % (rec.vehicle_id.name, start_odo)
            )

    # ─────────────────────────────────────────────
    # REMOVE
    # ─────────────────────────────────────────────

    def action_remove(self):
        for rec in self:
            last_history = rec.history_ids.sorted('id')[-1:]
            if last_history:
                # Get current primary meter reading for end_odometer
                meter = rec._get_primary_odometer(rec.vehicle_id.id)
                end_odo = (
                    meter.current_value if meter
                    else rec.vehicle_id.odometer or 0.0
                )
                last_history.write({
                    'removal_date': fields.Date.today(),
                    'end_odometer': end_odo,
                })
                # Trigger end_odometer writeback via history method
                last_history._update_asset_odometer_on_removal(end_odo)

            rec.write({
                'location': 'workshop',
                'vehicle_id': False,
                'status': 'removed',
                'position': False,
            })
            rec.message_post(body=_('Removed from vehicle.'))

    # ─────────────────────────────────────────────
    # SMART BUTTON
    # ─────────────────────────────────────────────

    def action_view_history(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('History — %s') % self.name,
            'res_model': 'fleet.subassembly.history',
            'view_mode': 'list,form',
            'domain': [('subassembly_id', '=', self.id)],
        }


# ─────────────────────────────────────────────────────────────────────────────
# HISTORY MODEL
# ─────────────────────────────────────────────────────────────────────────────

class FleetSubAssemblyHistory(models.Model):
    _name = "fleet.subassembly.history"
    _description = "Sub Assembly History"
    _order = "install_date desc, id desc"

    subassembly_id = fields.Many2one(
        "fleet.subassembly", ondelete='cascade', index=True,
    )
    vehicle_id = fields.Many2one(
        "fleet.vehicle", required=True, ondelete='cascade',
    )
    position = fields.Selection([
        ('front_left',  'Front Left'),
        ('front_right', 'Front Right'),
        ('rear_left',   'Rear Left'),
        ('rear_right',  'Rear Right'),
    ])
    install_date = fields.Date()
    removal_date = fields.Date()

    # ─────────────────────────────────────────────
    # ODOMETER — START (auto-filled on install)
    # ─────────────────────────────────────────────
    start_odometer = fields.Float(
        string='Start Odometer',
        digits=(16, 2),
        help='Auto-filled from the vehicle\'s primary fleet.asset.odometer '
             'when the subassembly is installed.',
    )

    # ─────────────────────────────────────────────
    # ODOMETER — END (entered by user OR auto on remove)
    # When written, updates fleet.asset.odometer + creates history entry
    # ─────────────────────────────────────────────
    end_odometer = fields.Float(
        string='End Odometer / Current Reading',
        digits=(16, 2),
        help='Enter the odometer reading at removal.\n'
             'This value will be written back to the Asset Odometer '
             'for this vehicle if it is greater than the current reading.',
    )
    odometer_updated = fields.Boolean(
        string='Odometer Updated', readonly=True, default=False,
        help='Set to True when end_odometer has been written back '
             'to fleet.asset.odometer.',
    )

    # ─────────────────────────────────────────────
    # METER METADATA — copied from fleet.asset.odometer at install time
    # Stored so the history record is self-contained even if meter changes
    # ─────────────────────────────────────────────
    odometer_type_id = fields.Many2one(
        'fleet.odometer.type',
        string='Meter Type',
        readonly=True,
        help='Meter type that was active at install time.',
    )
    odometer_uom = fields.Selection([
        ('km', 'km'),
        ('hr', 'hr'),
    ], string='UOM', readonly=True)
    is_api_driven = fields.Boolean(
        string='API Driven', readonly=True,
        help='Whether the meter was API-driven at install time.',
    )
    is_primary = fields.Boolean(
        string='Primary Meter', readonly=True,
    )
    last_updated = fields.Datetime(
        string='Meter Last Updated', readonly=True,
        help='The last_updated timestamp from fleet.asset.odometer '
             'at the time end_odometer was written back.',
    )

    # ─────────────────────────────────────────────
    # COMPUTED
    # ─────────────────────────────────────────────
    wear_percentage = fields.Float(
        string='Wear %',
        compute='_compute_wear',
        store=True,
        digits=(5, 2),
        help='(end_odometer - start_odometer) / start_odometer × 100',
    )
    usage = fields.Float(
        string='Usage (km/hr)',
        compute='_compute_wear',
        store=True,
        digits=(16, 2),
        help='end_odometer - start_odometer',
    )
    remarks = fields.Text()

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('start_odometer', 'end_odometer')
    def _compute_wear(self):
        for rec in self:
            if rec.end_odometer and rec.start_odometer:
                rec.usage = rec.end_odometer - rec.start_odometer
                if rec.start_odometer > 0:
                    rec.wear_percentage = (rec.usage / rec.start_odometer) * 100
                else:
                    rec.wear_percentage = 0.0
            else:
                rec.usage = 0.0
                rec.wear_percentage = 0.0

    # ─────────────────────────────────────────────
    # WRITE — end_odometer writeback on manual edit
    # ─────────────────────────────────────────────

    def write(self, vals):
        """
        When end_odometer is manually updated by the user
        (e.g. editing the history line directly),
        trigger the same writeback logic as removal.
        """
        result = super().write(vals)
        if 'end_odometer' in vals:
            for rec in self:
                if rec.end_odometer and not rec.odometer_updated:
                    rec._update_asset_odometer_on_removal(rec.end_odometer)
        return result

    # ─────────────────────────────────────────────
    # ODOMETER WRITEBACK
    # ─────────────────────────────────────────────

    def _update_asset_odometer_on_removal(self, end_value):
        """
        When end_odometer is set (on removal or manual edit):

        1. Find the primary fleet.asset.odometer for the vehicle
        2. Only write if end_value > current meter value (no backwards)
        3. Calls action_update_from_work_order() which:
             - Updates current_value on fleet.asset.odometer
             - Creates a fleet.asset.odometer.history entry
               with source='work_order' (subassembly removal)
             - Triggers maintenance schedule checks
        4. Copies meter metadata fields to this history record
           so it is self-contained for auditing.
        """
        self.ensure_one()
        if not self.vehicle_id or not end_value:
            return

        meter = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', self.vehicle_id.id),
            ('is_primary', '=', True),
        ], limit=1)

        if not meter:
            meter = self.env['fleet.asset.odometer'].search([
                ('vehicle_id', '=', self.vehicle_id.id),
            ], limit=1)

        if not meter:
            return

        if end_value <= meter.current_value:
            # Don't go backwards
            return

        # Write back via history-aware method (creates fleet.asset.odometer.history)
        ref = (
            f"Subassembly {self.subassembly_id.name} removal"
            if self.subassembly_id else "Subassembly removal"
        )
        meter.action_update_from_work_order(end_value, work_order_ref=ref)

        # Copy meter metadata to this history record for self-contained audit
        self.sudo().write({
            'odometer_type_id': meter.odometer_type_id.id,
            'odometer_uom': meter.uom,
            'is_api_driven': meter.is_api_driven,
            'is_primary': meter.is_primary,
            'last_updated': meter.last_updated or fields.Datetime.now(),
            'odometer_updated': True,
        })

        # Also update vehicle.odometer if date qualifies
        vehicle = self.vehicle_id
        today = fields.Date.today()
        if not vehicle.odometer_date or today >= vehicle.odometer_date:
            vehicle.sudo().write({
                'odometer': end_value,
                'odometer_date': today,
            })