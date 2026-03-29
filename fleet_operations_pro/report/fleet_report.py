# -*- coding: utf-8 -*-

from odoo import models, fields, api, tools


class FleetVehicleReport(models.Model):
    _name = 'fleet.vehicle.report'
    _description = 'Fleet Vehicle Analysis Report'
    _auto = False
    _rec_name = 'vehicle_id'
    
    vehicle_id = fields.Many2one('fleet.vehicle', string='Vehicle', readonly=True)
    category_id = fields.Many2one('fleet.vehicle.category', string='Category', readonly=True)
    status_id = fields.Many2one('fleet.vehicle.status', string='Status', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    
    # Cost Metrics
    total_cost = fields.Monetary(string='Total Cost', readonly=True, currency_field='currency_id')
    fuel_cost = fields.Monetary(string='Fuel Cost', readonly=True, currency_field='currency_id')
    maintenance_cost = fields.Monetary(string='Maintenance Cost', readonly=True, currency_field='currency_id')
    toll_cost = fields.Monetary(string='Toll Cost', readonly=True, currency_field='currency_id')
    
    # Distance Metrics
    total_distance = fields.Float(string='Total Distance (km)', readonly=True)
    cost_per_km = fields.Float(string='Cost per KM', readonly=True)
    
    # Fuel Metrics
    fuel_quantity = fields.Float(string='Fuel Quantity (L)', readonly=True)
    fuel_efficiency = fields.Float(string='Fuel Efficiency (km/L)', readonly=True)
    
    # Trip Metrics
    trip_count = fields.Integer(string='Total Trips', readonly=True)
    
    # Rental Metrics
    rental_count = fields.Integer(string='Rental Count', readonly=True)
    rental_revenue = fields.Monetary(string='Rental Revenue', readonly=True, currency_field='currency_id')
    
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    
    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'fleet_vehicle_report')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW fleet_vehicle_report AS (
                SELECT
                    v.id as id,
                    v.id as vehicle_id,
                    v.category_id as category_id,
                    v.status_id as status_id,
                    v.company_id as company_id,
                    v.currency_id as currency_id,
                    
                    -- Cost metrics
                    COALESCE(SUM(c.amount), 0) as total_cost,
                    COALESCE(SUM(CASE WHEN cc.code = 'fuel' THEN c.amount ELSE 0 END), 0) as fuel_cost,
                    COALESCE(SUM(CASE WHEN cc.code = 'maintenance' THEN c.amount ELSE 0 END), 0) as maintenance_cost,
                    COALESCE(SUM(CASE WHEN cc.code = 'toll' THEN c.amount ELSE 0 END), 0) as toll_cost,
                    
                    -- Distance metrics
                    COALESCE(SUM(t.distance), 0) as total_distance,
                    CASE 
                        WHEN SUM(t.distance) > 0 THEN SUM(c.amount) / SUM(t.distance)
                        ELSE 0
                    END as cost_per_km,
                    
                    -- Fuel metrics
                    COALESCE(SUM(f.quantity), 0) as fuel_quantity,
                    CASE 
                        WHEN SUM(f.quantity) > 0 THEN SUM(t.distance) / SUM(f.quantity)
                        ELSE 0
                    END as fuel_efficiency,
                    
                    -- Trip metrics
                    COUNT(DISTINCT t.id) as trip_count,
                    
                    -- Rental metrics
                    COUNT(DISTINCT r.id) as rental_count,
                    COALESCE(SUM(r.total_rental_amount), 0) as rental_revenue
                    
                FROM fleet_vehicle v
                LEFT JOIN fleet_cost_record c ON c.vehicle_id = v.id
                LEFT JOIN fleet_cost_category cc ON cc.id = c.category_id
                LEFT JOIN fleet_trip t ON t.vehicle_id = v.id
                LEFT JOIN fleet_fuel_log f ON f.vehicle_id = v.id
                LEFT JOIN fleet_rental_contract r ON r.id IN (
                    SELECT rental_id FROM fleet_rental_vehicle_rel WHERE vehicle_id = v.id
                )
                GROUP BY v.id, v.category_id, v.status_id, v.company_id, v.currency_id
            )
        """)


class FleetDriverReport(models.Model):
    _name = 'fleet.driver.report'
    _description = 'Fleet Driver Performance Report'
    _auto = False
    _rec_name = 'driver_id'
    
    driver_id = fields.Many2one('fleet.driver', string='Driver', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    
    # Trip Metrics
    trip_count = fields.Integer(string='Total Trips', readonly=True)
    total_distance = fields.Float(string='Total Distance (km)', readonly=True)
    
    # Fuel Metrics
    fuel_logs_count = fields.Integer(string='Fuel Entries', readonly=True)
    fuel_cost = fields.Monetary(string='Fuel Cost', readonly=True, currency_field='currency_id')
    
    # Safety Metrics
    violation_count = fields.Integer(string='Violations', readonly=True)
    total_violation_points = fields.Integer(string='Violation Points', readonly=True)
    training_count = fields.Integer(string='Training Sessions', readonly=True)
    
    # Maintenance Metrics
    maintenance_count = fields.Integer(string='Maintenance Records', readonly=True)
    
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    
    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'fleet_driver_report')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW fleet_driver_report AS (
                SELECT
                    d.id as id,
                    d.id as driver_id,
                    d.company_id as company_id,
                    c.currency_id as currency_id,
                    
                    -- Trip metrics
                    COUNT(DISTINCT t.id) as trip_count,
                    COALESCE(SUM(t.distance), 0) as total_distance,
                    
                    -- Fuel metrics
                    COUNT(DISTINCT f.id) as fuel_logs_count,
                    COALESCE(SUM(f.total_cost), 0) as fuel_cost,
                    
                    -- Safety metrics
                    COUNT(DISTINCT v.id) as violation_count,
                    COALESCE(SUM(v.points), 0) as total_violation_points,
                    COUNT(DISTINCT tr.id) as training_count,
                    
                    -- Maintenance metrics (via assigned vehicles)
                    COUNT(DISTINCT m.id) as maintenance_count
                    
                FROM fleet_driver d
                LEFT JOIN res_company c ON c.id = d.company_id
                LEFT JOIN fleet_trip t ON t.driver_id = d.id
                LEFT JOIN fleet_fuel_log f ON f.driver_id = d.id
                LEFT JOIN fleet_driver_violation v ON v.driver_id = d.id
                LEFT JOIN fleet_driver_training tr ON tr.driver_id = d.id
                LEFT JOIN fleet_driver_assignment da ON da.driver_id = d.id AND da.date_end IS NULL
                LEFT JOIN fleet_maintenance m ON m.vehicle_id = da.vehicle_id
                GROUP BY d.id, d.company_id, c.currency_id
            )
        """)


class FleetMaintenanceReport(models.Model):
    _name = 'fleet.maintenance.report'
    _description = 'Fleet Maintenance Analysis Report'
    _auto = False
    _rec_name = 'maintenance_type_id'
    
    maintenance_type_id = fields.Many2one('fleet.maintenance.type', string='Maintenance Type', readonly=True)
    vehicle_id = fields.Many2one('fleet.vehicle', string='Vehicle', readonly=True)
    category_id = fields.Many2one('fleet.vehicle.category', string='Vehicle Category', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    
    # Counts
    maintenance_count = fields.Integer(string='Maintenance Count', readonly=True)
    
    # Cost
    total_cost = fields.Monetary(string='Total Cost', readonly=True, currency_field='currency_id')
    average_cost = fields.Monetary(string='Average Cost', readonly=True, currency_field='currency_id')
    
    # Service Provider
    service_provider = fields.Char(string='Service Provider', readonly=True)
    
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    
    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'fleet_maintenance_report')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW fleet_maintenance_report AS (
                SELECT
                    ROW_NUMBER() OVER (ORDER BY mt.id, v.id) as id,
                    mt.id as maintenance_type_id,
                    v.id as vehicle_id,
                    v.category_id as category_id,
                    m.company_id as company_id,
                    m.currency_id as currency_id,
                    m.service_provider as service_provider,
                    
                    COUNT(m.id) as maintenance_count,
                    COALESCE(SUM(m.cost), 0) as total_cost,
                    COALESCE(AVG(m.cost), 0) as average_cost
                    
                FROM fleet_maintenance m
                JOIN fleet_maintenance_type mt ON mt.id = m.maintenance_type_id
                JOIN fleet_vehicle v ON v.id = m.vehicle_id
                GROUP BY mt.id, v.id, v.category_id, m.company_id, m.currency_id, m.service_provider
            )
        """)


class FleetRentalReport(models.Model):
    _name = 'fleet.rental.report'
    _description = 'Fleet Rental Revenue Report'
    _auto = False
    _rec_name = 'rental_id'
    
    rental_id = fields.Many2one('fleet.rental.contract', string='Rental Contract', readonly=True)
    customer_id = fields.Many2one('res.partner', string='Customer', readonly=True)
    vehicle_id = fields.Many2one('fleet.vehicle', string='Vehicle', readonly=True)
    status = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('active', 'Active'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('overdue', 'Overdue'),
    ], string='Status', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    
    # Date fields
    start_date = fields.Date(string='Start Date', readonly=True)
    end_date = fields.Date(string='End Date', readonly=True)
    duration_days = fields.Integer(string='Duration (Days)', readonly=True)
    
    # Financial
    rental_amount = fields.Monetary(string='Rental Amount', readonly=True, currency_field='currency_id')
    deposit_amount = fields.Monetary(string='Deposit', readonly=True, currency_field='currency_id')
    total_amount = fields.Monetary(string='Total Amount', readonly=True, currency_field='currency_id')
    
    # Usage
    fuel_cost = fields.Monetary(string='Fuel Cost', readonly=True, currency_field='currency_id')
    toll_cost = fields.Monetary(string='Toll Cost', readonly=True, currency_field='currency_id')
    total_distance = fields.Float(string='Distance (km)', readonly=True)
    
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)
    
    def init(self):
        tools.drop_view_if_exists(self.env.cr, 'fleet_rental_report')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW fleet_rental_report AS (
                SELECT
                    r.id as id,
                    r.id as rental_id,
                    r.customer_id as customer_id,
                    rv.vehicle_id as vehicle_id,
                    r.state as status,
                    r.company_id as company_id,
                    c.currency_id as currency_id,
                    
                    r.start_date as start_date,
                    r.end_date as end_date,
                    (r.end_date - r.start_date) as duration_days,
                    
                    r.rental_rate as rental_amount,
                    r.deposit_amount as deposit_amount,
                    r.total_rental_amount as total_amount,
                    
                    COALESCE((SELECT SUM(f.total_cost) FROM fleet_fuel_log f WHERE f.rental_contract_id = r.id), 0) as fuel_cost,
                    COALESCE((SELECT SUM(t.amount) FROM fleet_toll_record t WHERE t.rental_contract_id = r.id), 0) as toll_cost,
                    COALESCE((SELECT SUM(tr.distance) FROM fleet_trip tr WHERE tr.rental_contract_id = r.id), 0) as total_distance
                    
                FROM fleet_rental_contract r
                LEFT JOIN res_company c ON c.id = r.company_id
                LEFT JOIN fleet_rental_vehicle_rel rv ON rv.rental_id = r.id
            )
        """)
