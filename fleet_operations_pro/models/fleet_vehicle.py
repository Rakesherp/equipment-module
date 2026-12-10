# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.fields import Command
from odoo.exceptions import ValidationError
from datetime import timedelta


class FleetVehicle(models.Model):
    _name = 'fleet.vehicle'
    _description = 'Fleet Vehicle'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name, license_plate'

    # ─────────────────────────────────────────────
    # BASIC INFO
    # ─────────────────────────────────────────────
    image = fields.Image(string='Vehicle Image', max_width=1024, max_height=1024)
    name = fields.Char(string='Vehicle Name', required=True, tracking=True)
    license_plate = fields.Char(string='License Plate', required=True, tracking=True)
    vin_sn = fields.Char(string='VIN/Chassis Number', tracking=True)
    grouping_sensor = fields.Char(
        string='Grouping Sensor',
        help='Castlematic vehicle name — used to match API responses.',
    )
    castlematic_object_id = fields.Integer(
        string='Castlematic Object ID',
        help='Numeric ID assigned by Castlematic ERP to this vehicle.\n'
             'Populated automatically by the Object ID Discovery cron.\n'
             'Used by API-1 and API-2 as the object_id in POST requests.',
        copy=False,
    )

    category_id = fields.Many2one('fleet.vehicle.category', string='Category', required=True, tracking=True)
    project_id = fields.Many2one('project.project', string='Current Project', tracking=True)
    brand = fields.Char(string='Brand/Make', tracking=True)
    model = fields.Char(string='Model', tracking=True)
    model_year = fields.Integer(string='Model Year', tracking=True)
    color = fields.Char(tracking=True)
    asset_type = fields.Selection([
        ('vehicle', 'Vehicle'), ('machine', 'Machine'), ('equipment', 'Equipment'),
    ], tracking=True)

    # ─────────────────────────────────────────────
    # ENGINE & FUEL
    # ─────────────────────────────────────────────
    engine_type = fields.Char(string='Engine Type')
    fuel_type_id = fields.Many2one('fleet.fuel.type', string='Fuel Type', tracking=True)
    fuel_tank_capacity = fields.Float(string='Fuel Tank Capacity (L)', tracking=True)
    target_km_per_litre = fields.Float(
        string='Target Fuel Efficiency (km/L)',
        digits=(10, 2),
        tracking=True,
        help='Fills below this km per litre are flagged on the fleet dashboard.',
    )
    current_fuel_level = fields.Float(
        string='Current Fuel Level (L)', compute='_compute_current_fuel_level', store=True,
    )
    fuel_percentage = fields.Float(
        string='Fuel Level (%)', compute='_compute_fuel_percentage', store=True,
    )

    # ─────────────────────────────────────────────
    # STATUS
    # ─────────────────────────────────────────────
    status_id = fields.Many2one('fleet.vehicle.status', string='Status', required=True, tracking=True)
    state = fields.Selection([
        ('available', 'Available'),
        ('rented', 'Rented'),
        ('in_maintenance', 'In Maintenance'),
        ('out_of_service', 'Out of Service'),
        ('sold', 'Sold'),
        ('disposed', 'Disposed'),
    ], default='available', required=True, tracking=True)
    active = fields.Boolean(default=True)

    # ─────────────────────────────────────────────
    # ACQUISITION
    # ─────────────────────────────────────────────
    acquisition_date = fields.Date(tracking=True)
    acquisition_cost = fields.Monetary(currency_field='currency_id', tracking=True)
    disposal_date = fields.Date(tracking=True)
    disposal_value = fields.Monetary(currency_field='currency_id', tracking=True)

    # ─────────────────────────────────────────────
    # ODOMETER
    # ─────────────────────────────────────────────
    odometer = fields.Float(string='Last Odometer (km)', tracking=True)
    odometer_date = fields.Date(string='Odometer Date')

    # NEW: Many2many — user selects which meter types apply to this vehicle.
    # Changing this selection auto-creates/removes rows in fleet.asset.odometer.
    odometer_type_ids = fields.Many2many(
        'fleet.odometer.type',
        'fleet_vehicle_odometer_type_rel',
        'vehicle_id',
        'odometer_type_id',
        string='Odometer Types',
        help='Select which meter types apply to this vehicle.\n'
             'Each selected type will automatically create a meter row below.',
    )

    # NEW: One2many — child table showing one row per selected odometer type
    asset_odometer_ids = fields.One2many(
        'fleet.asset.odometer',
        'vehicle_id',
        string='Odometer Meters',
    )

    # ─────────────────────────────────────────────
    # FINANCIAL
    # ─────────────────────────────────────────────
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id, required=True,
    )
    company_id = fields.Many2one(
        'res.company', default=lambda self: self.env.company, required=True,
    )
    seats = fields.Integer(string='Number of Seats')
    doors = fields.Integer(string='Number of Doors')
    notes = fields.Text()

    # ─────────────────────────────────────────────
    # RELATED RECORDS
    # ─────────────────────────────────────────────

    # Driver
    driver_assignment_ids = fields.One2many('fleet.driver.assignment', 'vehicle_id', string='Driver Assignments')
    current_driver_id = fields.Many2one('fleet.driver', compute='_compute_current_driver', store=False)

    # Fuel
    fuel_log_ids = fields.One2many('fleet.fuel.log', 'vehicle_id', string='Fuel Logs')
    fuel_log_count = fields.Integer(compute='_compute_fuel_log_count', store=False)
    average_fuel_efficiency = fields.Float(compute='_compute_average_fuel_efficiency', store=False, digits=(10, 2))

    # Maintenance
    maintenance_ids = fields.One2many('fleet.maintenance', 'vehicle_id', string='Maintenance Records')
    maintenance_count = fields.Integer(compute='_compute_maintenance_count', store=False)
    last_maintenance_date = fields.Date(compute='_compute_last_maintenance_date', store=False)
    total_maintenance_cost = fields.Monetary(
        compute='_compute_total_maintenance_cost', store=False, currency_field='currency_id',
    )

    # Cost
    cost_record_ids = fields.One2many('fleet.cost.record', 'vehicle_id', string='Cost Records')
    cost_record_count = fields.Integer(compute='_compute_cost_record_count', store=False)
    total_cost = fields.Monetary(compute='_compute_total_cost', store=False, currency_field='currency_id')
    cost_per_km = fields.Monetary(compute='_compute_cost_per_km', store=False, currency_field='currency_id')

    # Certificates
    certificate_ids = fields.One2many('fleet.vehicle.certificate', 'vehicle_id', string='Certificates')
    certificate_count = fields.Integer(compute='_compute_certificate_count', store=False)
    expired_certificate_count = fields.Integer(compute='_compute_expired_certificate_count', store=False)
    expiring_soon_certificate_count = fields.Integer(compute='_compute_expiring_soon_certificate_count', store=False)
    has_certificate_issues = fields.Boolean(compute='_compute_has_certificate_issues', store=False)

    # Rental
    rental_contract_ids = fields.Many2many(
        'fleet.rental.contract', 'fleet_rental_vehicle_rel', 'vehicle_id', 'rental_id',
    )
    rental_count = fields.Integer(compute='_compute_rental_count', store=False)
    current_rental_id = fields.Many2one('fleet.rental.contract', compute='_compute_current_rental', store=False)
    is_rented = fields.Boolean(compute='_compute_is_rented', store=False)

    # Toll
    toll_record_ids = fields.One2many('fleet.toll.record', 'vehicle_id', string='Toll Records')
    toll_count = fields.Integer(compute='_compute_toll_count', store=False)
    total_toll_cost = fields.Monetary(compute='_compute_total_toll_cost', store=False, currency_field='currency_id')

    # Trips
    trip_ids = fields.One2many('fleet.trip', 'vehicle_id', string='Trips')
    trip_count = fields.Integer(compute='_compute_trip_count', store=False)
    total_distance = fields.Float(compute='_compute_total_distance', store=False)

    # Insurance
    insurance_ids = fields.One2many('fleet.insurance', 'vehicle_id', string='Insurance Policies')
    insurance_count = fields.Integer(compute='_compute_insurance_count', store=False)
    current_insurance_id = fields.Many2one('fleet.insurance', compute='_compute_current_insurance', store=False)

    # Log Sheet
    log_sheet_ids = fields.One2many('fleet.log.sheet', 'vehicle_id', string='Log Sheet Records')
    log_sheet_count = fields.Integer(compute='_compute_log_sheet_count', store=False)

    # Subassembly — FIXED: was using log_sheet_ids
    subassembly_ids = fields.One2many('fleet.subassembly', 'vehicle_id', string='Sub Assembly Records')
    subassembly_count = fields.Integer(compute='_compute_subassembly_count', store=False)

    _sql_constraints = [
        ('license_plate_unique', 'unique(license_plate)', 'License plate must be unique!'),
        ('vin_sn_unique', 'unique(vin_sn)', 'VIN/Chassis number must be unique!'),
        ('fuel_tank_capacity_positive', 'CHECK(fuel_tank_capacity >= 0)', 'Fuel tank capacity must be positive!'),
        ('odometer_positive', 'CHECK(odometer >= 0)', 'Odometer reading must be positive!'),
    ]

    # ─────────────────────────────────────────────
    # ONCHANGE — auto-sync odometer meter lines
    # ─────────────────────────────────────────────

    @api.onchange('odometer_type_ids')
    def _onchange_odometer_type_ids(self):
        """
        When the user adds or removes an odometer type on an EXISTING vehicle:
        - ADD type    → create fleet.asset.odometer directly via ORM (vehicle has id)
        - REMOVE type → unlink the matching line directly

        For NEW (unsaved) vehicles:
        - Do nothing here — create() handles line creation after the record is saved.
          Attempting Command.create() on a NewId vehicle causes a NOT NULL
          constraint error on odometer_type_id because Odoo 18 tries to flush
          the One2many insert before vehicle_id exists in the DB.
        """
        # If the vehicle is not yet saved (NewId), skip onchange entirely.
        # create() will handle line creation after the vehicle record is persisted.
        if not self._origin.id:
            return

        # Existing vehicle — sync lines directly via ORM
        vehicle_id = self._origin.id

        existing = self.env['fleet.asset.odometer'].search([
            ('vehicle_id', '=', vehicle_id),
        ])
        existing_map = {
            line.odometer_type_id.id: line
            for line in existing
            if line.odometer_type_id
        }
        selected_ids = set(self.odometer_type_ids.ids)
        existing_ids = set(existing_map.keys())

        # Remove lines whose type was deselected
        for type_id in existing_ids - selected_ids:
            existing_map[type_id].unlink()

        # Create lines for newly selected types
        for type_id in selected_ids - existing_ids:
            otype = self.env['fleet.odometer.type'].browse(type_id)
            self.env['fleet.asset.odometer'].create({
                'vehicle_id': vehicle_id,
                'odometer_type_id': type_id,
                'current_value': 0.0,
                'is_api_driven': False,
                'is_primary': False,
                'sequence': otype.sequence,
            })

    # ─────────────────────────────────────────────
    # CREATE — ensure odometer lines exist on first save
    # (onchange handles existing records; create handles new records
    #  that are saved without going through onchange first)
    # ─────────────────────────────────────────────

    @api.model_create_multi
    def create(self, vals_list):
        vehicles = super().create(vals_list)
        for vehicle in vehicles:
            # After create, if odometer_type_ids were set but
            # no asset_odometer_ids lines exist yet, create them now
            existing_type_ids = vehicle.asset_odometer_ids.mapped('odometer_type_id').ids
            for otype in vehicle.odometer_type_ids:
                if otype.id not in existing_type_ids:
                    self.env['fleet.asset.odometer'].create({
                        'vehicle_id': vehicle.id,
                        'odometer_type_id': otype.id,
                        'current_value': 0.0,
                        'is_api_driven': False,
                        'is_primary': False,
                        'sequence': otype.sequence,
                    })
        return vehicles

    # ─────────────────────────────────────────────
    # COMPUTES
    # ─────────────────────────────────────────────

    @api.depends('fuel_log_ids', 'fuel_log_ids.quantity', 'fuel_tank_capacity')
    def _compute_current_fuel_level(self):
        """FIXED: uses final_fuel_level from latest log, not fill quantity."""
        for vehicle in self:
            latest = self.env['fleet.fuel.log'].search(
                [('vehicle_id', '=', vehicle.id)], limit=1, order='date desc, id desc'
            )
            if latest:
                level = getattr(latest, 'final_fuel_level', 0) or latest.quantity
                vehicle.current_fuel_level = min(level, vehicle.fuel_tank_capacity or level)
            else:
                vehicle.current_fuel_level = 0.0

    @api.depends('current_fuel_level', 'fuel_tank_capacity')
    def _compute_fuel_percentage(self):
        for v in self:
            v.fuel_percentage = (
                (v.current_fuel_level / v.fuel_tank_capacity) * 100
                if v.fuel_tank_capacity > 0 else 0.0
            )

    def _compute_current_driver(self):
        for vehicle in self:
            assignment = self.env['fleet.driver.assignment'].search([
                ('vehicle_id', '=', vehicle.id),
                ('date_start', '<=', fields.Date.today()),
                '|', ('date_end', '=', False), ('date_end', '>=', fields.Date.today()),
            ], limit=1, order='date_start desc')
            vehicle.current_driver_id = assignment.driver_id if assignment else False

    def _compute_fuel_log_count(self):
        for v in self:
            v.fuel_log_count = len(v.fuel_log_ids)

    @api.depends('fuel_log_ids', 'fuel_log_ids.fuel_efficiency', 'fuel_log_ids.date')
    def _compute_average_fuel_efficiency(self):
        for vehicle in self:
            six_months_ago = fields.Date.today() - timedelta(days=180)
            recent = vehicle.fuel_log_ids.filtered(
                lambda l: l.fuel_efficiency > 0 and l.date and l.date >= six_months_ago
            )
            if recent:
                total_w, total_wt = 0.0, 0.0
                for log in recent:
                    days_old = (fields.Date.today() - log.date).days
                    w = max(1.0, 180 - days_old) / 180
                    total_w += log.fuel_efficiency * w
                    total_wt += w
                vehicle.average_fuel_efficiency = total_w / total_wt if total_wt > 0 else 0.0
            else:
                all_logs = vehicle.fuel_log_ids.filtered(lambda l: l.fuel_efficiency > 0)
                vehicle.average_fuel_efficiency = (
                    sum(all_logs.mapped('fuel_efficiency')) / len(all_logs) if all_logs else 0.0
                )

    def _compute_maintenance_count(self):
        for v in self:
            v.maintenance_count = len(v.maintenance_ids)

    def _compute_log_sheet_count(self):
        for v in self:
            v.log_sheet_count = len(v.log_sheet_ids)

    def _compute_subassembly_count(self):
        """FIXED: was incorrectly using log_sheet_ids."""
        for v in self:
            v.subassembly_count = len(v.subassembly_ids)

    def _compute_last_maintenance_date(self):
        for v in self:
            last = self.env['fleet.maintenance'].search(
                [('vehicle_id', '=', v.id), ('state', '=', 'completed')],
                limit=1, order='date desc'
            )
            v.last_maintenance_date = last.date if last else False

    def _compute_total_maintenance_cost(self):
        for v in self:
            v.total_maintenance_cost = sum(
                v.maintenance_ids.filtered(lambda m: m.state == 'completed').mapped('cost')
            )

    def _compute_cost_record_count(self):
        for v in self:
            v.cost_record_count = len(v.cost_record_ids)

    def _compute_total_cost(self):
        for v in self:
            v.total_cost = sum(v.cost_record_ids.mapped('amount'))

    def _compute_cost_per_km(self):
        for v in self:
            v.cost_per_km = v.total_cost / v.odometer if v.odometer > 0 else 0.0

    def _compute_certificate_count(self):
        for v in self:
            v.certificate_count = len(v.certificate_ids.filtered(lambda c: c.active))

    def _compute_expired_certificate_count(self):
        for v in self:
            v.expired_certificate_count = len(
                v.certificate_ids.filtered(lambda c: c.state == 'expired' and c.active)
            )

    def _compute_expiring_soon_certificate_count(self):
        for v in self:
            v.expiring_soon_certificate_count = len(
                v.certificate_ids.filtered(lambda c: c.state == 'expiring_soon' and c.active)
            )

    def _compute_has_certificate_issues(self):
        for v in self:
            v.has_certificate_issues = (
                v.expired_certificate_count > 0 or v.expiring_soon_certificate_count > 0
            )

    def _compute_rental_count(self):
        for v in self:
            v.rental_count = len(v.rental_contract_ids)

    def _compute_current_rental(self):
        for v in self:
            active = v.rental_contract_ids.filtered(lambda r: r.state == 'active')
            v.current_rental_id = active[0] if active else False

    def _compute_is_rented(self):
        for v in self:
            v.is_rented = bool(v.current_rental_id)

    def _compute_toll_count(self):
        for v in self:
            v.toll_count = len(v.toll_record_ids)

    def _compute_total_toll_cost(self):
        for v in self:
            v.total_toll_cost = sum(v.toll_record_ids.mapped('amount'))

    def _compute_trip_count(self):
        for v in self:
            v.trip_count = len(v.trip_ids)

    def _compute_total_distance(self):
        for v in self:
            v.total_distance = sum(v.trip_ids.mapped('distance'))

    def _compute_insurance_count(self):
        for v in self:
            v.insurance_count = len(v.insurance_ids)

    def _compute_current_insurance(self):
        today = fields.Date.today()
        for v in self:
            current = v.insurance_ids.filtered(lambda i: i.start_date <= today <= i.end_date)
            v.current_insurance_id = current[0] if current else False

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────

    @api.constrains('model_year')
    def _check_model_year(self):
        for v in self:
            if v.model_year and (v.model_year < 1900 or v.model_year > 2100):
                raise ValidationError(_('Model year must be between 1900 and 2100'))

    @api.constrains('acquisition_date', 'disposal_date')
    def _check_dates(self):
        for v in self:
            if v.acquisition_date and v.disposal_date and v.disposal_date < v.acquisition_date:
                raise ValidationError(_('Disposal date cannot be before acquisition date'))

    @api.constrains('license_plate')
    def _check_duplicate_license_plate(self):
        for v in self:
            if v.license_plate:
                dup = self.search([
                    ('license_plate', '=ilike', v.license_plate),
                    ('id', '!=', v.id),
                    ('active', 'in', [True, False]),
                ], limit=1)
                if dup:
                    raise ValidationError(
                        _('License plate "%s" already exists for vehicle "%s".')
                        % (v.license_plate, dup.name)
                    )

    # ─────────────────────────────────────────────
    # AVAILABILITY CHECK — FIXED
    # ─────────────────────────────────────────────

    def check_availability(self, start_date, end_date):
        """
        FIXED: Uses blacklist of blocked states (not whitelist of available).
        Returns: (is_available, blocking_record, blocking_type)
        """
        self.ensure_one()
        BLOCKED_STATES = ['rented', 'in_maintenance', 'out_of_service', 'sold', 'disposed']
        if self.state in BLOCKED_STATES:
            return (False, None, 'status')

        overlapping = self.env['fleet.rental.contract'].search([
            ('vehicle_ids', 'in', [self.id]),
            ('state', 'in', ['confirmed', 'active']),
            '|',
            '&', ('start_date', '<=', start_date), ('end_date', '>=', start_date),
            '&', ('start_date', '<=', end_date), ('end_date', '>=', end_date),
        ], limit=1)
        if overlapping:
            return (False, overlapping, 'rental')

        maintenance = self.env['fleet.maintenance'].search([
            ('vehicle_id', '=', self.id),
            ('state', 'in', ['scheduled', 'in_progress']),
            ('date', '>=', start_date),
            ('date', '<=', end_date),
        ], limit=1)
        if maintenance:
            return (False, maintenance, 'maintenance')

        return (True, None, None)

    # ─────────────────────────────────────────────
    # EXISTING ACTIONS
    # ─────────────────────────────────────────────

    def _refresh_operational_state(self):
        """Mark the vehicle in maintenance while a job or maintenance order is open."""
        JobSheet = self.env.get('workshop.job.sheet')
        Maintenance = self.env['fleet.maintenance']
        locked = ('out_of_service', 'sold', 'disposed')
        for vehicle in self:
            if vehicle.state in locked:
                continue
            open_maintenance = Maintenance.search_count([
                ('vehicle_id', '=', vehicle.id),
                '|',
                ('state', '=', 'in_progress'),
                '&',
                ('state', '=', 'scheduled'),
                ('date', '<=', fields.Date.today()),
            ])
            open_jobs = 0
            if JobSheet is not None:
                open_jobs = JobSheet.search_count([
                    ('vehicle_id', '=', vehicle.id),
                    ('state', '!=', 'done'),
                ])
            if open_maintenance or open_jobs:
                if vehicle.state != 'in_maintenance':
                    vehicle.state = 'in_maintenance'
            elif vehicle.state == 'in_maintenance':
                vehicle.state = 'available'

    def action_update_odometer(self):
        """Action to update odometer reading."""
        return {
            'type': 'ir.actions.act_window',
            'name': _('Update Odometer'),
            'res_model': 'fleet.vehicle',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'current',
        }

    # ─────────────────────────────────────────────
    # NAME
    # ─────────────────────────────────────────────

    def name_get(self):
        return [(v.id, f"[{v.license_plate}] {v.name}") for v in self]

    @api.model
    def _name_search(self, name, domain=None, operator='ilike', limit=None, order=None):
        if domain is None:
            domain = []
        if name:
            domain = ['|', '|',
                      ('license_plate', operator, name),
                      ('name', operator, name),
                      ('vin_sn', operator, name)] + domain
        return self._search(domain, limit=limit, order=order)