# -*- coding: utf-8 -*-
# Part of TK Construction Extended. See LICENSE file for full copyright and licensing details.
from odoo import api, fields, models


class ConstructionEquipmentAvailability(models.Model):
    _name = 'construction.equipment.availability'
    _description = "Equipment Daily Availability Log"
    _order = 'date desc, id desc'

    equipment_id = fields.Many2one('construction.equipment', string="Equipment", required=True, ondelete='cascade')
    date = fields.Date(string="Date", default=fields.Date.today, required=True)
    available_hours = fields.Float(string="Available Hours", default=24.0)
    operating_hours = fields.Float(string="Operating Hours")
    breakdown_hours = fields.Float(string="Breakdown Hours")
    maintenance_hours = fields.Float(string="Planned Maintenance Hours")
    idle_hours = fields.Float(string="Idle Hours", compute='_compute_idle', store=True)
    availability_percentage = fields.Float(string="Availability %", compute='_compute_availability', store=True)
    utilization_percentage = fields.Float(string="Utilization %", compute='_compute_availability', store=True)

    @api.depends('available_hours', 'operating_hours', 'breakdown_hours', 'maintenance_hours')
    def _compute_idle(self):
        for rec in self:
            rec.idle_hours = max(
                rec.available_hours - rec.operating_hours - rec.breakdown_hours - rec.maintenance_hours, 0.0)

    @api.depends('available_hours', 'operating_hours', 'breakdown_hours')
    def _compute_availability(self):
        for rec in self:
            rec.availability_percentage = (
                (rec.available_hours - rec.breakdown_hours) / rec.available_hours * 100.0
            ) if rec.available_hours else 0.0
            rec.utilization_percentage = (
                rec.operating_hours / rec.available_hours * 100.0
            ) if rec.available_hours else 0.0


class ConstructionEquipmentAnalyticsInherit(models.Model):
    _inherit = 'construction.equipment'

    total_maintenance_cost = fields.Monetary(string="Total Maintenance Cost", compute='_compute_maintenance_kpis')
    total_operating_hours = fields.Float(string="Total Operating Hours (Logged)", compute='_compute_maintenance_kpis')
    maintenance_cost_per_hour = fields.Monetary(string="Maintenance Cost / Hour", compute='_compute_maintenance_kpis')
    total_operating_cost_per_hour = fields.Monetary(string="Total Operating Cost / Hour",
                                                      compute='_compute_maintenance_kpis')
    breakdown_events = fields.Integer(string="Breakdown Events", compute='_compute_maintenance_kpis')
    mtbf_hours = fields.Float(string="MTBF (Hours)", compute='_compute_maintenance_kpis',
                               help="Mean Time Between Failures = Total operating hours / number of breakdowns.")
    mttr_hours = fields.Float(string="MTTR (Hours)", compute='_compute_maintenance_kpis',
                               help="Mean Time To Repair = average hours between a breakdown work order "
                                    "being opened and closed.")
    latest_availability_percentage = fields.Float(string="Latest Availability %", compute='_compute_maintenance_kpis')

    def _compute_maintenance_kpis(self):
        for rec in self:
            closed_workorders = rec.maintenance_workorder_ids.filtered(lambda w: w.state == 'closed')
            rec.total_maintenance_cost = sum(closed_workorders.mapped('total_cost'))
            operating_hours = sum(rec.availability_ids.mapped('operating_hours'))
            rec.total_operating_hours = operating_hours
            rec.maintenance_cost_per_hour = (rec.total_maintenance_cost / operating_hours) if operating_hours else 0.0
            rec.total_operating_cost_per_hour = (
                rec.maintenance_cost_per_hour + rec.fuel_cost_per_hour
                + rec.operator_cost_per_hour + rec.depreciation_cost_per_hour)

            breakdown_workorders = closed_workorders.filtered(lambda w: w.maintenance_type == 'breakdown')
            rec.breakdown_events = len(breakdown_workorders)
            rec.mtbf_hours = (operating_hours / rec.breakdown_events) if rec.breakdown_events else 0.0

            repair_durations = []
            for wo in breakdown_workorders:
                if wo.reported_date and wo.write_date:
                    delta = wo.write_date - wo.reported_date
                    repair_durations.append(delta.total_seconds() / 3600.0)
            rec.mttr_hours = (sum(repair_durations) / len(repair_durations)) if repair_durations else 0.0

            latest_log = rec.availability_ids[:1]
            rec.latest_availability_percentage = latest_log.availability_percentage if latest_log else 0.0
