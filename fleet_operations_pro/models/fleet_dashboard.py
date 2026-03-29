# -*- coding: utf-8 -*-

from odoo import models, fields, api
from datetime import datetime, timedelta
import logging

_logger = logging.getLogger(__name__)


class FleetDashboard(models.Model):
    _name = 'fleet.dashboard'
    _description = 'Fleet Dashboard'
    
    # This is a transient-like model but persistent for demo purposes
    # In production, dashboard data is typically computed on-the-fly
    
    @api.model
    def get_dashboard_data(self):
        """
        Get comprehensive dashboard data for fleet operations
        Returns a dictionary with all KPIs and chart data
        """
        try:
            company = self.env.company
            today = fields.Date.today()
            
            # Vehicle Statistics
            vehicles = self.env['fleet.vehicle'].search([('company_id', '=', company.id)])
            total_vehicles = len(vehicles)
            available_vehicles = len(vehicles.filtered(lambda v: v.state == 'available'))
            in_service_vehicles = len(vehicles.filtered(lambda v: v.state == 'in_service'))
            
            vehicle_by_status = {}
            vehicle_by_category = {}
            for vehicle in vehicles:
                status = vehicle.status_id.name if vehicle.status_id else 'Unknown'
                vehicle_by_status[status] = vehicle_by_status.get(status, 0) + 1
                
                category = vehicle.category_id.name if vehicle.category_id else 'Uncategorized'
                vehicle_by_category[category] = vehicle_by_category.get(category, 0) + 1
            
            # Rental Statistics
            rentals = self.env['fleet.rental.contract'].search([
                ('company_id', '=', company.id)
            ])
            active_rentals = rentals.filtered(lambda r: r.state == 'active')
            rental_revenue = sum(rentals.filtered(lambda r: r.state in ['active', 'completed']).mapped('total_rental_amount'))
            
            # Cost Statistics
            thirty_days_ago = today - timedelta(days=30)
            costs = self.env['fleet.cost.record'].search([
                ('company_id', '=', company.id),
                ('date', '>=', thirty_days_ago)
            ])
            total_costs = sum(costs.mapped('amount'))
            
            cost_by_category = {}
            for cost in costs:
                category = cost.category_id.name if cost.category_id else 'Other'
                cost_by_category[category] = cost_by_category.get(category, 0) + cost.amount
            
            # Fuel Statistics
            fuel_logs = self.env['fleet.fuel.log'].search([
                ('company_id', '=', company.id),
                ('date', '>=', thirty_days_ago)
            ])
            total_fuel_cost = sum(fuel_logs.mapped('total_cost'))
            total_fuel_quantity = sum(fuel_logs.mapped('quantity'))
            
            # Maintenance Statistics
            maintenances = self.env['fleet.maintenance'].search([
                ('company_id', '=', company.id),
                ('date', '>=', thirty_days_ago)
            ])
            total_maintenance_cost = sum(maintenances.mapped('cost'))
            
            # Certificate Expiry Alerts
            ninety_days_ahead = today + timedelta(days=90)
            expiring_certificates = self.env['fleet.vehicle.certificate'].search([
                ('company_id', '=', company.id),
                ('expiry_date', '<=', ninety_days_ahead),
                ('expiry_date', '>=', today)
            ])
            expired_certificates = self.env['fleet.vehicle.certificate'].search([
                ('company_id', '=', company.id),
                ('expiry_date', '<', today)
            ])
            
            # Driver Statistics
            drivers = self.env['fleet.driver'].search([])
            if 'company_id' in self.env['fleet.driver']._fields:
                drivers = self.env['fleet.driver'].search([('company_id', '=', company.id)])
            total_drivers = len(drivers)
            active_drivers = len(drivers.filtered(lambda d: d.employment_status == 'active'))
            
            # Driver Assignments
            assignments = self.env['fleet.driver.assignment'].search([])
            if 'company_id' in self.env['fleet.driver.assignment']._fields:
                assignments = self.env['fleet.driver.assignment'].search([('company_id', '=', company.id)])
            active_assignments = assignments.filtered(lambda a: a.is_active)
            
            # Driver Performance (violations and training)
            violations = self.env['fleet.driver.violation'].search([('date', '>=', thirty_days_ago)])
            if 'company_id' in self.env['fleet.driver.violation']._fields:
                violations = self.env['fleet.driver.violation'].search([
                    ('company_id', '=', company.id),
                    ('date', '>=', thirty_days_ago)
                ])
            
            trainings = self.env['fleet.driver.training'].search([('date', '>=', thirty_days_ago)])
            if 'company_id' in self.env['fleet.driver.training']._fields:
                trainings = self.env['fleet.driver.training'].search([
                    ('company_id', '=', company.id),
                    ('date', '>=', thirty_days_ago)
                ])
            
            # Trip Statistics
            trips = self.env['fleet.trip'].search([
                ('company_id', '=', company.id),
                ('date', '>=', thirty_days_ago)
            ])
            total_distance = sum(trips.mapped('distance'))
            total_trips = len(trips)
            
            # Top Cost Vehicles (last 30 days)
            vehicle_costs = {}
            for cost in costs:
                if cost.vehicle_id:
                    vehicle_name = cost.vehicle_id.name
                    vehicle_costs[vehicle_name] = vehicle_costs.get(vehicle_name, 0) + cost.amount
            
            top_cost_vehicles = sorted(vehicle_costs.items(), key=lambda x: x[1], reverse=True)[:5]
            
            # Calculate KPIs
            avg_cost_per_km = (total_costs / total_distance) if total_distance > 0 else 0
            avg_fuel_efficiency = (total_distance / total_fuel_quantity) if total_fuel_quantity > 0 else 0
            vehicle_utilization = (len(active_rentals) / total_vehicles * 100) if total_vehicles > 0 else 0
            
            # Fuel consumption trend (last 6 months)
            fuel_trend = []
            for i in range(6, 0, -1):
                month_start = (today.replace(day=1) - timedelta(days=i*30)).replace(day=1)
                month_end = (month_start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
                
                month_fuel = self.env['fleet.fuel.log'].search([
                    ('company_id', '=', company.id),
                    ('date', '>=', month_start),
                    ('date', '<=', month_end)
                ])
                
                fuel_trend.append({
                    'month': month_start.strftime('%B %Y'),
                    'quantity': sum(month_fuel.mapped('quantity')),
                    'cost': sum(month_fuel.mapped('total_cost'))
                })
            
            # Upcoming Maintenance
            upcoming_maintenance = self.env['fleet.maintenance.schedule'].search([
                ('company_id', '=', company.id),
                ('next_maintenance_date', '<=', ninety_days_ahead),
                ('next_maintenance_date', '>=', today),
                ('active', '=', True)
            ], order='next_maintenance_date asc', limit=5)
            
            # Driver License Expiry
            expiring_licenses = drivers.filtered(
                lambda d: d.license_expiry_date and 
                d.license_expiry_date <= ninety_days_ahead and 
                d.license_expiry_date >= today
            )
            
            # Top Performing Drivers (by safety score)
            top_drivers = drivers.filtered(lambda d: d.safety_score > 0).sorted(
                key=lambda d: d.safety_score, reverse=True
            )[:5]
            
            return {
                'kpis': {
                    'total_vehicles': total_vehicles,
                    'available_vehicles': available_vehicles,
                    'in_service_vehicles': in_service_vehicles,
                    'total_drivers': total_drivers,
                    'active_drivers': active_drivers,
                    'active_assignments': len(active_assignments),
                    'active_rentals': len(active_rentals),
                    'total_costs': total_costs,
                    'rental_revenue': rental_revenue,
                    'avg_cost_per_km': avg_cost_per_km,
                    'avg_fuel_efficiency': avg_fuel_efficiency,
                    'vehicle_utilization': vehicle_utilization,
                    'total_distance': total_distance,
                    'total_trips': total_trips,
                    'total_fuel_cost': total_fuel_cost,
                    'total_maintenance_cost': total_maintenance_cost,
                    'violations_count': len(violations),
                    'trainings_count': len(trainings),
                },
                'charts': {
                    'vehicle_by_status': [{'name': k, 'value': v} for k, v in vehicle_by_status.items()],
                    'vehicle_by_category': [{'name': k, 'value': v} for k, v in vehicle_by_category.items()],
                    'cost_by_category': [{'name': k, 'value': v} for k, v in cost_by_category.items()],
                    'top_cost_vehicles': [{'name': k, 'value': v} for k, v in top_cost_vehicles],
                    'fuel_trend': fuel_trend,
                    'top_drivers': [{
                        'name': d.name,
                        'safety_score': d.safety_score,
                        'license_number': d.license_number,
                        'image': d.image_128 if hasattr(d, 'image_128') and d.image_128 else False
                    } for d in top_drivers],
                },
                'alerts': {
                    'expiring_certificates': len(expiring_certificates),
                    'expired_certificates': len(expired_certificates),
                    'expiring_cert_details': [{
                        'vehicle': cert.vehicle_id.name,
                        'certificate': cert.certificate_type_id.name,
                        'expiry_date': cert.expiry_date.strftime('%Y-%m-%d')
                    } for cert in expiring_certificates[:5]],
                'upcoming_maintenance': [{
                    'vehicle': maint.vehicle_id.name if maint.vehicle_id else 'All Vehicles',
                    'maintenance_type': maint.maintenance_type_id.name,
                    'due_date': maint.next_maintenance_date.strftime('%Y-%m-%d') if maint.next_maintenance_date else '',
                    'odometer_due': maint.next_due_odometer if hasattr(maint, 'next_due_odometer') else 0
                } for maint in upcoming_maintenance],
                    'expiring_licenses': [{
                        'driver': d.name,
                        'license_number': d.license_number,
                        'expiry_date': d.license_expiry_date.strftime('%Y-%m-%d')
                    } for d in expiring_licenses[:5]],
                }
            }
        except Exception as e:
            _logger.error(f"Error in get_dashboard_data: {str(e)}", exc_info=True)
            # Return empty/default data structure on error
            return {
                'kpis': {
                    'total_vehicles': 0,
                    'available_vehicles': 0,
                    'in_service_vehicles': 0,
                    'total_drivers': 0,
                    'active_drivers': 0,
                    'active_assignments': 0,
                    'active_rentals': 0,
                    'total_costs': 0,
                    'rental_revenue': 0,
                    'avg_cost_per_km': 0,
                    'avg_fuel_efficiency': 0,
                    'vehicle_utilization': 0,
                    'total_distance': 0,
                    'total_trips': 0,
                    'total_fuel_cost': 0,
                    'total_maintenance_cost': 0,
                    'violations_count': 0,
                    'trainings_count': 0,
                },
                'charts': {
                    'vehicle_by_status': [],
                    'vehicle_by_category': [],
                    'cost_by_category': [],
                    'top_cost_vehicles': [],
                    'fuel_trend': [],
                    'top_drivers': [],
                },
                'alerts': {
                    'expiring_certificates': 0,
                    'expired_certificates': 0,
                    'expiring_cert_details': [],
                    'upcoming_maintenance': [],
                    'expiring_licenses': [],
                }
            }
