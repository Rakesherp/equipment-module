# from odoo import models, fields, api
# from datetime import timedelta
# from odoo.exceptions import ValidationError
#
#
# class MaintenanceSchedule(models.Model):
#     _name = "maintenance.schedule"
#     _description = "Maintenance Schedule"
#     _inherit = ["mail.thread", "mail.activity.mixin"]
#
#     name = fields.Char(required=True, tracking=True)
#
#     equipment_id = fields.Many2one(
#         "equipment.asset",
#         required=True,
#         tracking=True
#     )
#
#     project_id = fields.Many2one(
#         "project.project",
#         related="equipment_id.project_id",
#         store=True
#     )
#
#     job_sheet_ids = fields.One2many(
#         "workshop.job.sheet",
#         "schedule_id",
#         string="Job Sheets"
#     )
#
#     maintenance_type = fields.Selection([
#         ("preventive", "Preventive"),
#         ("breakdown", "Breakdown"),
#     ], default="preventive", tracking=True)
#
#     interval_days = fields.Integer()
#     last_service_date = fields.Date()
#
#     next_service_date = fields.Date(
#         compute="_compute_next_service_date",
#         store=True
#     )
#
#     state = fields.Selection([
#         ("draft", "Draft"),
#         ("scheduled", "Scheduled"),
#         ("in_progress", "In Progress"),
#         ("done", "Done"),
#         ("cancel", "Cancelled"),
#     ], default="draft", tracking=True)
#
#     checklist_ids = fields.One2many(
#         "maintenance.checklist",
#         "schedule_id"
#     )
#
#     # =========================
#     # COMPUTE
#     # =========================
#     @api.depends("last_service_date", "interval_days")
#     def _compute_next_service_date(self):
#         for rec in self:
#             if rec.last_service_date and rec.interval_days:
#                 rec.next_service_date = rec.last_service_date + timedelta(days=rec.interval_days)
#             elif rec.interval_days:
#                 rec.next_service_date = fields.Date.today() + timedelta(days=rec.interval_days)
#             else:
#                 rec.next_service_date = False
#
#     # =========================
#     # ACTIONS (IMPORTANT)
#     # =========================
#     def action_schedule(self):
#         for rec in self:
#             rec.state = "scheduled"
#
#     def action_start(self):
#         for rec in self:
#             rec.state = "in_progress"
#
#     def action_done(self):
#         for rec in self:
#             rec.state = "done"
#             rec.last_service_date = fields.Date.today()
#
#     def action_cancel(self):
#         for rec in self:
#             rec.state = "cancel"
#
#     # =========================
#     # CRON
#     # =========================
#     def _generate_pm_jobs(self):
#         today = fields.Date.today()
#
#         schedules = self.search([
#             ("next_service_date", "<=", today),
#             ("maintenance_type", "=", "preventive"),
#             ("state", "=", "scheduled")
#         ])
#
#         for rec in schedules:
#
#             existing = self.env["workshop.job.sheet"].search([
#                 ("schedule_id", "=", rec.id),
#                 ("state", "!=", "done")
#             ], limit=1)
#
#             if existing:
#                 continue
#
#             job = self.env["workshop.job.sheet"].create({
#                 "vehicle_id": rec.equipment_id.id,
#                 "maintenance_type": "preventive",
#                 "schedule_id": rec.id,
#             })
#
#             for checklist in rec.checklist_ids:
#                 self.env["maintenance.checklist"].create({
#                     "job_sheet_id": job.id,
#                     "schedule_id": rec.id,
#                     "name": checklist.name,
#                     "parameter": checklist.parameter,
#                     "expected_value": checklist.expected_value,
#                 })
#
#             rec.last_service_date = today
#
#     # =========================
#     # VALIDATION
#     # =========================
#     @api.constrains("interval_days")
#     def _check_interval(self):
#         for rec in self:
#             if rec.interval_days < 0:
#                 raise ValidationError("Interval cannot be negative.")
#
#     # =========================
#     # SMART BUTTON ACTION
#     # =========================
#     def action_view_jobs(self):
#         return {
#             "type": "ir.actions.act_window",
#             "name": "Job Sheets",
#             "res_model": "workshop.job.sheet",
#             "view_mode": "list,form",
#             "domain": [("schedule_id", "=", self.id)],
#         }