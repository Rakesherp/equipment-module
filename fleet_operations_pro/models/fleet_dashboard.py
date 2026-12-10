# -*- coding: utf-8 -*-

from datetime import timedelta
from dateutil.relativedelta import relativedelta
from datetime import date
import logging

from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)


class FleetDashboard(models.Model):
    _name = 'fleet.dashboard'
    _description = 'Fleet Dashboard'

    @api.model
    def get_dashboard_data(self, project_id=False):
        """Return live Fleet Dashboard KPIs, charts and alerts.

        The dashboard intentionally uses real records only.  No mock/random
        values are generated here; the OWL client simply renders this payload.
        """
        try:
            company = self.env.company
            today = fields.Date.today()
            period_start = today - timedelta(days=29)
            period_end = today
            ninety_days_ahead = today + timedelta(days=90)
            thirty_days_ahead = today + timedelta(days=30)
            project_id = int(project_id) if project_id else False

            # -----------------------------------------------------------------
            # VEHICLES
            # -----------------------------------------------------------------
            vehicle_domain = [
                ('company_id', '=', company.id),
                ('active', '=', True),
            ]
            project_vehicles = self.env['fleet.vehicle'].search(
                vehicle_domain + [('project_id', '!=', False)]
            )
            projects = [{
                'id': project.id,
                'name': project.display_name,
            } for project in project_vehicles.project_id.sorted(key=lambda project: project.name or '')]
            if project_id:
                vehicle_domain.append(('project_id', '=', project_id))
            vehicles = self.env['fleet.vehicle'].search(vehicle_domain)
            total_vehicles = len(vehicles)
            available_vehicles = len(vehicles.filtered(
                lambda v: v.state == 'available'
            ))
            in_service_vehicles = len(vehicles.filtered(
                lambda v: v.state == 'in_maintenance'
            ))
            rented_vehicles = len(vehicles.filtered(
                lambda v: v.state == 'rented'
            ))

            vehicle_by_status = {}
            vehicle_by_category = {}
            for vehicle in vehicles:
                status = vehicle.status_id.name if vehicle.status_id else _('Unknown')
                vehicle_by_status[status] = vehicle_by_status.get(status, 0) + 1

                category = vehicle.category_id.name if vehicle.category_id else _('Uncategorized')
                vehicle_by_category[category] = vehicle_by_category.get(category, 0) + 1

            # -----------------------------------------------------------------
            # RENTALS
            # -----------------------------------------------------------------
            rental_domain = [
                ('company_id', '=', company.id),
                ('state', 'in', ('active', 'completed')),
                ('start_date', '<=', period_end),
                ('end_date', '>=', period_start),
            ]
            if project_id:
                rental_domain.append(('project_id', '=', project_id))
            rentals = self.env['fleet.rental.contract'].search(rental_domain)
            active_rentals = rentals.filtered(lambda contract: contract.state == 'active')
            rental_revenue = self._revenue_in_period(rentals, period_start, period_end)

            # -----------------------------------------------------------------
            # COSTS - 30 DAY WINDOW
            # fleet.cost.record already receives completed maintenance costs,
            # so maintenance is NOT added a second time here.
            # Fuel is tracked separately and is not automatically copied into
            # fleet.cost.record, therefore it is added to operating cost.
            # -----------------------------------------------------------------
            cost_domain = [
                ('company_id', '=', company.id),
                ('date', '>=', period_start),
                ('date', '<=', period_end),
                ('vehicle_id', 'in', vehicles.ids),
            ]
            cost_records = self.env['fleet.cost.record'].search(cost_domain)
            other_costs = sum(cost_records.mapped('amount'))

            cost_by_category = {}
            for cost in cost_records:
                category = cost.category_id.name if cost.category_id else _('Other')
                cost_by_category[category] = cost_by_category.get(category, 0.0) + cost.amount

            # -----------------------------------------------------------------
            # FUEL - 30 DAY WINDOW
            # -----------------------------------------------------------------
            fuel_logs = self.env['fleet.fuel.log'].search([
                ('company_id', '=', company.id),
                ('vehicle_id', 'in', vehicles.ids),
                ('date', '>=', period_start),
                ('date', '<=', period_end),
            ])
            total_fuel_cost = sum(fuel_logs.mapped('total_cost'))
            total_fuel_quantity = sum(fuel_logs.mapped('quantity'))

            total_operating_cost = other_costs + total_fuel_cost

            # Use the actual fuel-log distance calculation for fuel efficiency.
            # odometer_difference is zero for the first fill, so only positive
            # measured distances contribute to the weighted fleet average.
            measured_fuel_distance = sum(
                max(log.odometer_difference or 0.0, 0.0)
                for log in fuel_logs
            )
            avg_fuel_efficiency = (
                measured_fuel_distance / total_fuel_quantity
                if total_fuel_quantity > 0 else 0.0
            )

            # -----------------------------------------------------------------
            # DAILY LOG SHEETS / TRIPS
            # Log sheets are the primary operational distance source because
            # they are populated by the daily Castlematic integration.
            # Trips are used only when there are no usable log sheets at all.
            # -----------------------------------------------------------------
            log_sheets = self.env['fleet.log.sheet'].search([
                ('vehicle_id', 'in', vehicles.ids),
                ('date', '>=', period_start),
                ('date', '<=', period_end),
                ('state', 'in', ('confirmed', 'done')),
            ])

            if log_sheets:
                total_distance = sum(log_sheets.mapped('distance_travelled'))
                total_running_hours = sum(log_sheets.mapped('running_hours'))
                total_trips = len(log_sheets)
                distance_source = 'Daily Log Sheets'
                operational_vehicle_ids = set(log_sheets.mapped('vehicle_id').ids)
            else:
                trips = self.env['fleet.trip'].search([
                    ('company_id', '=', company.id),
                    ('vehicle_id', 'in', vehicles.ids),
                    ('date', '>=', period_start),
                    ('date', '<=', period_end),
                ])
                total_distance = sum(trips.mapped('distance'))
                total_running_hours = 0.0
                total_trips = len(trips)
                distance_source = 'Trips (fallback)'
                operational_vehicle_ids = set(trips.mapped('vehicle_id').ids)

            active_operational_vehicles = len(operational_vehicle_ids)
            vehicle_utilization = (
                active_operational_vehicles / total_vehicles * 100.0
                if total_vehicles else 0.0
            )
            avg_cost_per_km = (
                total_operating_cost / total_distance
                if total_distance > 0 else 0.0
            )

            # -----------------------------------------------------------------
            # MAINTENANCE
            # -----------------------------------------------------------------
            maintenances = self.env['fleet.maintenance'].search([
                ('company_id', '=', company.id),
                ('vehicle_id', 'in', vehicles.ids),
                ('date', '>=', period_start),
                ('date', '<=', period_end),
            ])
            total_maintenance_cost = sum(maintenances.mapped('cost'))
            completed_maintenance_count = len(
                maintenances.filtered(lambda m: m.state == 'completed')
            )
            open_maintenance = self.env['fleet.maintenance'].search([
                ('company_id', '=', company.id),
                ('vehicle_id', 'in', vehicles.ids),
                ('state', 'in', ('scheduled', 'in_progress')),
            ])

            schedule_domain = [
                ('company_id', '=', company.id),
                ('active', '=', True),
            ]
            if project_id:
                schedule_domain.extend([
                    '|',
                    ('vehicle_id', 'in', vehicles.ids),
                    ('apply_to_all_vehicles', '=', True),
                ])
            schedules = self.env['fleet.maintenance.schedule'].search(schedule_domain)
            overdue_schedules = schedules.filtered(lambda schedule: schedule.is_overdue)
            due_soon_schedules = schedules.filtered(
                lambda schedule: self._schedule_due_soon(schedule, today, thirty_days_ahead)
            )
            attention_schedules = (overdue_schedules | due_soon_schedules).sorted(
                key=lambda schedule: (
                    0 if schedule.is_overdue else 1,
                    schedule.next_maintenance_date or date.max,
                    schedule.km_until_due or 0.0,
                    schedule.id,
                )
            )[:8]

            # -----------------------------------------------------------------
            # CERTIFICATES
            # -----------------------------------------------------------------
            certificate_domain = [('company_id', '=', company.id)]
            if project_id:
                certificate_domain.append(('vehicle_id', 'in', vehicles.ids))
            expiring_certificates = self.env['fleet.vehicle.certificate'].search(
                certificate_domain + [
                    ('expiry_date', '<=', ninety_days_ahead),
                    ('expiry_date', '>=', today),
                ],
                order='expiry_date asc',
            )
            expired_certificates = self.env['fleet.vehicle.certificate'].search(
                certificate_domain + [('expiry_date', '<', today)],
                order='expiry_date asc',
            )

            # -----------------------------------------------------------------
            # DRIVERS
            # -----------------------------------------------------------------
            drivers_model = self.env['fleet.driver']
            if 'company_id' in drivers_model._fields:
                drivers = drivers_model.search([('company_id', '=', company.id)])
            else:
                drivers = drivers_model.search([])

            total_drivers = len(drivers)
            active_drivers = len(drivers.filtered(
                lambda d: d.employment_status == 'active'
            ))

            assignments_model = self.env['fleet.driver.assignment']
            assignment_domain = []
            if 'company_id' in assignments_model._fields:
                assignment_domain.append(('company_id', '=', company.id))
            if project_id:
                assignment_domain.append(('vehicle_id', 'in', vehicles.ids))
            assignments = assignments_model.search(assignment_domain)
            active_assignments = assignments.filtered(lambda a: a.is_active)

            violations_model = self.env['fleet.driver.violation']
            violation_domain = [('date', '>=', period_start)]
            if 'company_id' in violations_model._fields:
                violation_domain.append(('company_id', '=', company.id))
            violations = violations_model.search(violation_domain)

            trainings_model = self.env['fleet.driver.training']
            training_domain = [('date', '>=', period_start)]
            if 'company_id' in trainings_model._fields:
                training_domain.append(('company_id', '=', company.id))
            trainings = trainings_model.search(training_domain)

            expiring_licenses = drivers.filtered(
                lambda d: (
                    d.license_expiry_date
                    and today <= d.license_expiry_date <= ninety_days_ahead
                )
            ).sorted(key=lambda d: d.license_expiry_date)[:5]

            top_drivers = drivers.filtered(
                lambda d: d.safety_score and d.safety_score > 0
            ).sorted(key=lambda d: d.safety_score, reverse=True)[:5]

            # -----------------------------------------------------------------
            # TOP COST VEHICLES
            # Use cost records + fuel, avoiding duplicate maintenance costs.
            # -----------------------------------------------------------------
            vehicle_costs = {}
            vehicle_lookup = {}
            for cost in cost_records:
                if cost.vehicle_id:
                    vehicle_id = cost.vehicle_id.id
                    vehicle_lookup[vehicle_id] = cost.vehicle_id
                    vehicle_costs[vehicle_id] = vehicle_costs.get(vehicle_id, 0.0) + cost.amount

            for fuel in fuel_logs:
                if fuel.vehicle_id:
                    vehicle_id = fuel.vehicle_id.id
                    vehicle_lookup[vehicle_id] = fuel.vehicle_id
                    vehicle_costs[vehicle_id] = vehicle_costs.get(vehicle_id, 0.0) + fuel.total_cost

            top_cost_vehicles = sorted(
                vehicle_costs.items(), key=lambda item: item[1], reverse=True
            )[:5]
            max_top_cost = max(
                (value for _, value in top_cost_vehicles), default=0.0
            )

            top_cost_data = []
            for vehicle_id, value in top_cost_vehicles:
                vehicle = vehicle_lookup[vehicle_id]
                top_cost_data.append({
                    'id': vehicle.id,
                    'name': vehicle.name,
                    'value': value,
                    'percentage': (
                        value / max_top_cost * 100.0
                        if max_top_cost else 0.0
                    ),
                    'license_plate': vehicle.license_plate or '',
                })

            # -----------------------------------------------------------------
            # FUEL TREND - six complete/current calendar months
            # -----------------------------------------------------------------
            fuel_trend = []
            current_month = today.replace(day=1)
            for offset in range(5, -1, -1):
                month_start = current_month - relativedelta(months=offset)
                month_end = month_start + relativedelta(months=1, days=-1)
                month_fuel = self.env['fleet.fuel.log'].search([
                    ('company_id', '=', company.id),
                    ('vehicle_id', 'in', vehicles.ids),
                    ('date', '>=', month_start),
                    ('date', '<=', month_end),
                ])
                fuel_trend.append({
                    'month': month_start.strftime('%b %Y'),
                    'quantity': sum(month_fuel.mapped('quantity')),
                    'cost': sum(month_fuel.mapped('total_cost')),
                })

            # -----------------------------------------------------------------
            # RESPONSE
            # -----------------------------------------------------------------
            return {
                'meta': {
                    'company_name': company.name,
                    'currency_symbol': company.currency_id.symbol or '',
                    'currency_code': company.currency_id.name or '',
                    'period_start': period_start.strftime('%Y-%m-%d'),
                    'period_end': period_end.strftime('%Y-%m-%d'),
                    'distance_source': distance_source,
                },
                'kpis': {
                    'total_vehicles': total_vehicles,
                    'available_vehicles': available_vehicles,
                    'in_service_vehicles': in_service_vehicles,
                    'rented_vehicles': rented_vehicles,
                    'total_drivers': total_drivers,
                    'active_drivers': active_drivers,
                    'active_assignments': len(active_assignments),
                    'active_rentals': len(active_rentals),
                    'other_costs': other_costs,
                    'total_costs': total_operating_cost,
                    'rental_revenue': rental_revenue,
                    'avg_cost_per_km': avg_cost_per_km,
                    'avg_fuel_efficiency': avg_fuel_efficiency,
                    'vehicle_utilization': vehicle_utilization,
                    'active_operational_vehicles': active_operational_vehicles,
                    'total_distance': total_distance,
                    'total_running_hours': total_running_hours,
                    'total_trips': total_trips,
                    'total_fuel_cost': total_fuel_cost,
                    'total_fuel_quantity': total_fuel_quantity,
                    'total_maintenance_cost': total_maintenance_cost,
                    'completed_maintenance_count': completed_maintenance_count,
                    'open_maintenance_count': len(open_maintenance),
                    'maintenance_due_count': len(due_soon_schedules),
                    'maintenance_overdue_count': len(overdue_schedules),
                    'violations_count': len(violations),
                    'trainings_count': len(trainings),
                    'expired_certificates': len(expired_certificates),
                    'expiring_certificates': len(expiring_certificates),
                },
                'charts': {
                    'vehicle_by_status': [
                        {'name': key, 'value': value}
                        for key, value in vehicle_by_status.items()
                    ],
                    'vehicle_by_category': [
                        {'name': key, 'value': value}
                        for key, value in vehicle_by_category.items()
                    ],
                    'cost_by_category': [
                        {'name': key, 'value': value}
                        for key, value in sorted(
                            cost_by_category.items(),
                            key=lambda item: item[1],
                            reverse=True,
                        )
                    ],
                    'top_cost_vehicles': top_cost_data,
                    'fuel_trend': fuel_trend,
                    'top_drivers': [{
                        'name': driver.name,
                        'safety_score': driver.safety_score,
                        'license_number': driver.license_number,
                        'image': (
                            driver.image_128
                            if hasattr(driver, 'image_128') and driver.image_128
                            else False
                        ),
                    } for driver in top_drivers],
                },
                'alerts': {
                    'expiring_certificates': len(expiring_certificates),
                    'expired_certificates': len(expired_certificates),
                    'expiring_cert_details': [{
                        'id': cert.id,
                        'vehicle': cert.vehicle_id.name if cert.vehicle_id else _('Unknown'),
                        'certificate': (
                            cert.certificate_type_id.name
                            if cert.certificate_type_id else _('Certificate')
                        ),
                        'expiry_date': cert.expiry_date.strftime('%Y-%m-%d'),
                    } for cert in list(expired_certificates[:5]) + list(expiring_certificates[:5])],
                    'upcoming_maintenance': [{
                        'id': schedule.id,
                        'vehicle': (
                            schedule.vehicle_id.name
                            if schedule.vehicle_id else _('All Vehicles')
                        ),
                        'maintenance_type': schedule.maintenance_type_id.name,
                        'due_date': (
                            schedule.next_maintenance_date.strftime('%Y-%m-%d')
                            if schedule.next_maintenance_date else ''
                        ),
                        'odometer_due': schedule.next_maintenance_odometer or 0.0,
                        'current_odometer': schedule.current_vehicle_odometer or 0.0,
                        'days_until_due': schedule.days_until_due,
                        'units_until_due': schedule.km_until_due,
                        'overdue': schedule.is_overdue,
                    } for schedule in attention_schedules],
                    'expiring_licenses': [{
                        'id': driver.id,
                        'driver': driver.name,
                        'license_number': driver.license_number,
                        'expiry_date': driver.license_expiry_date.strftime('%Y-%m-%d'),
                    } for driver in expiring_licenses],
                },
                'projects': projects,
                'project_id': project_id or False,
                'workshop': self._workshop_snapshot(vehicles, fuel_logs, today),
                'drill': self._drill_targets(
                    vehicles=vehicles,
                    today=today,
                    period_start=period_start,
                    period_end=period_end,
                    fuel_logs=fuel_logs,
                    overdue_schedules=overdue_schedules,
                    expired_certificates=expired_certificates,
                    open_maintenance=open_maintenance,
                    project_id=project_id,
                ),
            }

        except Exception as exc:
            _logger.error(
                'Error in Fleet Dashboard get_dashboard_data: %s',
                exc,
                exc_info=True,
            )
            payload = self._empty_dashboard_data()
            payload['meta']['error'] = _(
                'The dashboard could not be calculated. Refresh the page. If the figures stay empty, check the server log.'
            )
            return payload

    @api.model
    def _revenue_in_period(self, contracts, period_start, period_end):
        total = 0.0
        for contract in contracts:
            if not contract.start_date or not contract.end_date:
                continue
            start = max(contract.start_date, period_start)
            end = min(contract.end_date, period_end)
            if end < start:
                continue
            overlap_days = (end - start).days + 1
            duration = contract.duration_days or overlap_days
            if duration <= 0:
                continue
            total += (contract.total_rental_amount or 0.0) * overlap_days / duration
        return total

    def _schedule_due_soon(self, schedule, today, thirty_days_ahead):
        if schedule.is_overdue:
            return False
        if schedule.schedule_by_time and schedule.next_maintenance_date:
            if today <= schedule.next_maintenance_date <= thirty_days_ahead:
                return True
        if schedule.schedule_by_odometer and schedule.next_maintenance_odometer:
            remaining = schedule.km_until_due or 0.0
            window = max(500.0, (schedule.odometer_interval or 0.0) * 0.1)
            if 0 < remaining <= window:
                return True
        return False

    def _workshop_snapshot(self, vehicles, fuel_logs=None, today=None):
        snapshot = {
            'open_jobs': 0,
            'draft': 0,
            'diagnosis': 0,
            'approved': 0,
            'waiting_parts': 0,
            'job_ids': [],
            'fuel_over_target': 0,
            'no_log_today': 0,
        }
        fuel_logs = fuel_logs if fuel_logs is not None else self.env['fleet.fuel.log']
        over_logs = fuel_logs.filtered(
            lambda log: log.fuel_efficiency
            and log.vehicle_id.target_km_per_litre
            and log.fuel_efficiency < log.vehicle_id.target_km_per_litre
        )
        snapshot['fuel_over_target'] = len(set(over_logs.mapped('vehicle_id').ids))
        if today and vehicles:
            logged_today = set(self.env['fleet.log.sheet'].search([
                ('vehicle_id', 'in', vehicles.ids),
                ('date', '=', today),
                ('state', 'in', ('confirmed', 'done')),
            ]).mapped('vehicle_id').ids)
            snapshot['no_log_today'] = len(vehicles.filtered(
                lambda vehicle: vehicle.id not in logged_today
                and vehicle.state not in ('sold', 'disposed', 'out_of_service')
            ))
        if not vehicles or 'workshop.job.sheet' not in self.env:
            return snapshot
        jobs = self.env['workshop.job.sheet'].search([
            ('vehicle_id', 'in', vehicles.ids),
            ('state', '!=', 'done'),
        ])
        snapshot.update({
            'open_jobs': len(jobs),
            'draft': len(jobs.filtered(lambda job: job.state == 'draft')),
            'diagnosis': len(jobs.filtered(lambda job: job.state == 'diagnosis')),
            'approved': len(jobs.filtered(lambda job: job.state == 'approved')),
            'job_ids': jobs.ids,
        })
        if jobs and 'spare.part.demand' in self.env:
            snapshot['waiting_parts'] = self.env['spare.part.demand'].search_count([
                ('job_sheet_id', 'in', jobs.ids),
                ('state', 'in', ('draft', 'approved')),
            ])
        return snapshot

    def _drill_targets(self, vehicles, today, period_start, period_end, fuel_logs,
                       overdue_schedules, expired_certificates, open_maintenance,
                       project_id=False):
        workshop = self._workshop_snapshot(vehicles, fuel_logs, today)
        over_logs = fuel_logs.filtered(
            lambda log: log.fuel_efficiency
            and log.vehicle_id.target_km_per_litre
            and log.fuel_efficiency < log.vehicle_id.target_km_per_litre
        )
        logged_today = set(self.env['fleet.log.sheet'].search([
            ('vehicle_id', 'in', vehicles.ids),
            ('date', '=', today),
            ('state', 'in', ('confirmed', 'done')),
        ]).mapped('vehicle_id').ids)
        missing_ids = vehicles.filtered(
            lambda vehicle: vehicle.id not in logged_today
            and vehicle.state not in ('sold', 'disposed', 'out_of_service')
        ).ids
        in_workshop_ids = vehicles.filtered(
            lambda vehicle: vehicle.state == 'in_maintenance'
        ).ids

        def target(model, name, record_ids):
            return {
                'model': model,
                'name': name,
                'domain': [('id', 'in', list(record_ids))],
            }

        period_start_value = fields.Date.to_string(period_start)
        period_end_value = fields.Date.to_string(period_end)
        open_jobs = target(
            'workshop.job.sheet', _('Open workshop jobs'), workshop['job_ids'],
        ) if 'workshop.job.sheet' in self.env else {
            'model': False, 'name': '', 'domain': [],
        }
        return {
            'vehicles': target('fleet.vehicle', _('Vehicles'), vehicles.ids),
            'in_workshop': target('fleet.vehicle', _('In workshop'), in_workshop_ids),
            'overdue_service': target(
                'fleet.maintenance.schedule', _('Overdue service'), overdue_schedules.ids,
            ),
            'expired_documents': target(
                'fleet.vehicle.certificate', _('Expired documents'), expired_certificates.ids,
            ),
            'open_jobs': open_jobs,
            'fuel_over_target': target(
                'fleet.fuel.log', _('Fuel over target'), over_logs.ids,
            ),
            'no_log_today': target('fleet.vehicle', _('No log today'), missing_ids),
            'open_maintenance': target(
                'fleet.maintenance', _('Open maintenance'), open_maintenance.ids,
            ),
            'fuel_logs': {
                'model': 'fleet.fuel.log',
                'name': _('Fuel logs'),
                'domain': [
                    ('vehicle_id', 'in', vehicles.ids),
                    ('date', '>=', period_start_value),
                    ('date', '<=', period_end_value),
                ],
            },
            'log_sheets': {
                'model': 'fleet.log.sheet',
                'name': _('Log sheets'),
                'domain': [
                    ('vehicle_id', 'in', vehicles.ids),
                    ('date', '>=', period_start_value),
                    ('date', '<=', period_end_value),
                    ('state', 'in', ['confirmed', 'done']),
                ],
            },
            'rentals': {
                'model': 'fleet.rental.contract',
                'name': _('Contracts in period'),
                'domain': [
                    ('state', 'in', ['active', 'completed']),
                    ('start_date', '<=', period_end_value),
                    ('end_date', '>=', period_start_value),
                ] + ([('project_id', '=', project_id)] if project_id else []),
            },
        }

    def _empty_dashboard_data(self):
        """Return a stable payload so the OWL template never receives None."""
        return {
            'meta': {
                'company_name': self.env.company.name,
                'currency_symbol': self.env.company.currency_id.symbol or '',
                'currency_code': self.env.company.currency_id.name or '',
                'period_start': '',
                'period_end': '',
                'distance_source': '',
                'error': '',
            },
            'kpis': {
                'total_vehicles': 0,
                'available_vehicles': 0,
                'in_service_vehicles': 0,
                'rented_vehicles': 0,
                'total_drivers': 0,
                'active_drivers': 0,
                'active_assignments': 0,
                'active_rentals': 0,
                'other_costs': 0,
                'total_costs': 0,
                'rental_revenue': 0,
                'avg_cost_per_km': 0,
                'avg_fuel_efficiency': 0,
                'vehicle_utilization': 0,
                'active_operational_vehicles': 0,
                'total_distance': 0,
                'total_running_hours': 0,
                'total_trips': 0,
                'total_fuel_cost': 0,
                'total_fuel_quantity': 0,
                'total_maintenance_cost': 0,
                'completed_maintenance_count': 0,
                'open_maintenance_count': 0,
                'maintenance_due_count': 0,
                'maintenance_overdue_count': 0,
                'violations_count': 0,
                'trainings_count': 0,
                'expired_certificates': 0,
                'expiring_certificates': 0,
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
            },
            'projects': [],
            'project_id': False,
            'workshop': {
                'open_jobs': 0,
                'draft': 0,
                'diagnosis': 0,
                'approved': 0,
                'waiting_parts': 0,
                'job_ids': [],
                'fuel_over_target': 0,
                'no_log_today': 0,
            },
            'drill': {},
        }
