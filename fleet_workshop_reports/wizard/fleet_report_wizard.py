from collections import defaultdict
from datetime import timedelta
from io import BytesIO

import xlsxwriter

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class FleetWorkshopReportWizard(models.TransientModel):
    _name = "fleet.workshop.report.wizard"
    _description = "Fleet Workshop Report Wizard"

    date_from = fields.Date(
        string="From Date",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    date_to = fields.Date(
        string="To Date",
        required=True,
        default=fields.Date.context_today,
    )
    vehicle_ids = fields.Many2many(
        "fleet.vehicle",
        string="Vehicles",
    )
    project_ids = fields.Many2many(
        "project.project",
        string="Sites / Projects",
    )
    report_type = fields.Selection(
        [
            ("service_checksheet", "Preventive Maintenance - Service Checksheet"),
            ("fuel", "Fuel Consumption"),
            ("daily_log", "Daily Progress / Digital Logsheet"),
        ],
        string="Report",
        required=True,
        default="service_checksheet",
    )

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise UserError(_("To Date cannot be earlier than From Date."))

    def action_export(self):
        self.ensure_one()

        if self.report_type == "service_checksheet":
            return self._export_service_checksheet()
        if self.report_type == "fuel":
            return self._export_fuel()
        return self._export_daily_log()

    # ------------------------------------------------------------------
    # COMMON HELPERS
    # ------------------------------------------------------------------

    def _vehicle_domain(self):
        domain = [("active", "=", True)]
        if self.vehicle_ids:
            domain.append(("id", "in", self.vehicle_ids.ids))
        if self.project_ids:
            domain.append(("project_id", "in", self.project_ids.ids))
        return domain

    def _format_date(self, value):
        return value.strftime("%d-%b-%Y") if value else ""

    def _new_workbook(self, title):
        output = BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True})
        workbook.set_properties({
            "title": title,
            "author": "Fleet Workshop Reports",
        })
        return output, workbook

    def _formats(self, workbook):
        return {
            "title": workbook.add_format({
                "bold": True, "font_size": 16, "align": "center",
                "valign": "vcenter",
            }),
            "subtitle": workbook.add_format({
                "italic": True, "font_size": 10, "align": "center",
            }),
            "header": workbook.add_format({
                "bold": True, "bg_color": "#D9EAF7", "border": 1,
                "align": "center", "valign": "vcenter", "text_wrap": True,
            }),
            "cell": workbook.add_format({"border": 1, "valign": "top"}),
            "date": workbook.add_format({
                "border": 1, "num_format": "dd-mmm-yyyy",
            }),
            "number": workbook.add_format({
                "border": 1, "num_format": "0.00",
            }),
            "percent": workbook.add_format({
                "border": 1, "num_format": "0.00%",
            }),
            "summary_header": workbook.add_format({
                "bold": True, "bg_color": "#E2F0D9", "border": 1,
            }),
            "summary_cell": workbook.add_format({"border": 1}),
        }

    def _download(self, filename, output):
        data = output.getvalue()
        attachment = self.env["ir.attachment"].create({
            "name": filename,
            "type": "binary",
            "datas": __import__("base64").b64encode(data),
            "res_model": self._name,
            "res_id": self.id,
            "mimetype": (
                "application/vnd.openxmlformats-officedocument."
                "spreadsheetml.sheet"
            ),
        })
        return {
            "type": "ir.actions.act_url",
            "url": f"/web/content/{attachment.id}?download=true",
            "target": "self",
        }

    # ------------------------------------------------------------------
    # 1. PREVENTIVE MAINTENANCE - SERVICE CHECKSHEET
    # ------------------------------------------------------------------

    def _export_service_checksheet(self):
        Schedule = self.env["fleet.maintenance.schedule"]
        vehicles = self.env["fleet.vehicle"].search(self._vehicle_domain())

        domain = [
            ("active", "=", True),
            "|",
            ("vehicle_id", "in", vehicles.ids),
            ("apply_to_all_vehicles", "=", True),
        ]
        schedules = Schedule.search(domain, order="vehicle_id, sequence, name")

        rows = []
        today = fields.Date.context_today(self)

        for schedule in schedules:
            vehicle = schedule.vehicle_id

            # apply_to_all_vehicles schedules need one row per selected vehicle
            target_vehicles = (
                vehicles if schedule.apply_to_all_vehicles and not vehicle else
                vehicle
            )
            if not target_vehicles:
                target_vehicles = vehicles if schedule.apply_to_all_vehicles else self.env["fleet.vehicle"]

            for target in target_vehicles:
                if self.vehicle_ids and target.id not in self.vehicle_ids.ids:
                    continue
                if self.project_ids and target.project_id.id not in self.project_ids.ids:
                    continue

                due_date = schedule.next_maintenance_date
                status = "Within Limits"

                if not target.active:
                    status = "Not Yet Active"
                elif due_date and due_date < today:
                    status = "OverDue"
                elif due_date:
                    reminder_days = schedule.reminder_days_before or 7
                    if due_date <= today + timedelta(days=reminder_days):
                        status = "Due-Soon"

                maint_domain = [
                    ("schedule_id", "=", schedule.id),
                    ("vehicle_id", "=", target.id),
                    ("state", "=", "completed"),
                ]
                last_maintenance = self.env["fleet.maintenance"].search(
                    maint_domain,
                    order="completion_date desc, date desc, id desc",
                    limit=1,
                )

                rows.append({
                    "asset": f"{target.name or ''} ({target.license_plate or ''})",
                    "asset_type": target.asset_type or "",
                    "site": target.project_id.name or "",
                    "checksheet": schedule.name or "",
                    # No direct Linked Items field exists on the current
                    # Fleet maintenance schedule model.
                    "linked_items": "",
                    "last_done": (
                        last_maintenance.completion_date
                        or last_maintenance.date
                        if last_maintenance else False
                    ),
                    "running_pct": self._service_running_percent(schedule),
                    "due_date": due_date,
                    "status": status,
                })

        output, workbook = self._new_workbook(
            "Preventive Maintenance - Service Checksheet Status"
        )
        fmt = self._formats(workbook)
        sheet = workbook.add_worksheet("Service Checksheet")

        sheet.merge_range("A1:I1", "PREVENTIVE MAINTENANCE - SERVICE CHECKSHEET STATUS", fmt["title"])
        sheet.merge_range(
            "A2:I2",
            f"As of {fields.Date.context_today(self).strftime('%d-%b-%Y')} | "
            f"Period: {self._format_date(self.date_from)} to {self._format_date(self.date_to)}",
            fmt["subtitle"],
        )

        headers = [
            "Asset Name (Code)", "Asset Type", "Site",
            "Service Checksheet Name", "Linked Items", "Last CS Done",
            "Running %", "Due Date", "Status",
        ]
        for col, header in enumerate(headers):
            sheet.write(3, col, header, fmt["header"])

        summary = defaultdict(int)
        for row_no, row in enumerate(rows, start=4):
            summary[row["status"]] += 1
            values = [
                row["asset"], row["asset_type"], row["site"],
                row["checksheet"], row["linked_items"],
                row["last_done"], row["running_pct"],
                row["due_date"], row["status"],
            ]
            for col, value in enumerate(values):
                if col in (5, 7):
                    sheet.write(row_no, col, value or "", fmt["date"])
                elif col == 6:
                    sheet.write_number(row_no, col, value or 0.0, fmt["percent"])
                else:
                    sheet.write(row_no, col, value or "", fmt["cell"])

        summary_row = 5 + len(rows)
        sheet.write(summary_row, 0, "Status", fmt["summary_header"])
        sheet.write(summary_row, 1, "No of SCS", fmt["summary_header"])
        for idx, status in enumerate(
            ["OverDue", "Due-Soon", "Within Limits", "Not Yet Active"]
        ):
            sheet.write(summary_row + 1 + idx, 0, status, fmt["summary_cell"])
            sheet.write_number(
                summary_row + 1 + idx, 1,
                summary.get(status, 0),
                fmt["summary_cell"],
            )

        widths = [26, 22, 24, 30, 42, 16, 14, 16, 18]
        for col, width in enumerate(widths):
            sheet.set_column(col, col, width)
        sheet.freeze_panes(4, 0)
        sheet.autofilter(3, 0, max(3, 3 + len(rows)), 8)

        workbook.close()
        return self._download(
            "preventive_maintenance_service_checksheet.xlsx", output
        )

    def _service_running_percent(self, schedule):
        # The current Fleet schedule has no explicit "Running %" field.
        # For meter-based schedules, use consumed interval percentage.
        if (
            schedule.schedule_by_odometer
            and schedule.odometer_interval
            and schedule.current_vehicle_odometer
        ):
            last = schedule.last_maintenance_odometer or 0.0
            consumed = max(schedule.current_vehicle_odometer - last, 0.0)
            return min(consumed / schedule.odometer_interval, 1.0)

        if schedule.schedule_by_time and schedule.next_maintenance_date:
            last_date = schedule.last_maintenance_date
            if last_date:
                total_days = (schedule.next_maintenance_date - last_date).days
                elapsed_days = (fields.Date.context_today(self) - last_date).days
                if total_days > 0:
                    return min(max(elapsed_days / total_days, 0.0), 1.0)

        return 0.0

    # ------------------------------------------------------------------
    # 2. FUEL CONSUMPTION
    # ------------------------------------------------------------------

    def _export_fuel(self):
        Log = self.env["fleet.log.sheet"]
        vehicles = self.env["fleet.vehicle"].search(self._vehicle_domain())

        logs = Log.search([
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            ("vehicle_id", "in", vehicles.ids),
        ], order="vehicle_id, date")

        grouped = defaultdict(lambda: {
            "hours": 0.0,
            "fuel": 0.0,
        })

        for log in logs:
            grouped[log.vehicle_id.id]["hours"] += (
                log.running_hours or log.engine_run_time or 0.0
            )
            grouped[log.vehicle_id.id]["fuel"] += (
                log.fuel_issued or log.filled or 0.0
            )

        rows = []
        summary = defaultdict(int)

        for vehicle in vehicles:
            hours = grouped[vehicle.id]["hours"]
            fuel = grouped[vehicle.id]["fuel"]
            actual = fuel / hours if hours > 0 else 0.0
            limit = vehicle.fuel_limit_ltr_hr or 0.0

            if hours <= 0 and fuel <= 0:
                status = "Non Running"
            elif hours > 0 and fuel <= 0:
                status = "No Fuel Feed-in"
            elif not limit:
                status = "No Limit"
            elif actual <= limit:
                status = "Better than Limit"
            else:
                status = "Worse than Limit"

            variance = (
                ((actual - limit) / limit) if limit else None
            )

            summary[status] += 1
            rows.append({
                "asset": f"{vehicle.name or ''} ({vehicle.license_plate or ''})",
                "asset_type": vehicle.asset_type or "",
                "site": vehicle.project_id.name or "",
                "hours": hours,
                "fuel": fuel,
                "actual": actual,
                "limit": limit,
                "variance": variance,
                "status": status,
            })

        output, workbook = self._new_workbook("Fuel Consumption Report")
        fmt = self._formats(workbook)
        sheet = workbook.add_worksheet("Fuel Consumption")

        sheet.merge_range("A1:I1", "FUEL CONSUMPTION REPORT (Equipment & Stores)", fmt["title"])
        sheet.merge_range(
            "A2:I2",
            f"Period: {self._format_date(self.date_from)} to "
            f"{self._format_date(self.date_to)} | All Selected Sites",
            fmt["subtitle"],
        )

        headers = [
            "Asset Name (Code)", "Asset Type", "Site", "Hours Run",
            "Total Fuel (Ltr)", "Fuel Ltr/Hr", "Limit Ltr/Hr",
            "Variance %", "Status",
        ]
        for col, header in enumerate(headers):
            sheet.write(3, col, header, fmt["header"])

        for row_no, row in enumerate(rows, start=4):
            vals = [
                row["asset"], row["asset_type"], row["site"],
                row["hours"], row["fuel"], row["actual"], row["limit"],
                row["variance"], row["status"],
            ]
            for col, value in enumerate(vals):
                if col in (3, 4, 5, 6):
                    sheet.write_number(row_no, col, value or 0.0, fmt["number"])
                elif col == 7:
                    if value is None:
                        sheet.write(row_no, col, "", fmt["cell"])
                    else:
                        sheet.write_number(row_no, col, value, fmt["percent"])
                else:
                    sheet.write(row_no, col, value or "", fmt["cell"])

        summary_row = 5 + len(rows)
        sheet.write(summary_row, 0, "Status", fmt["summary_header"])
        sheet.write(summary_row, 1, "No of Assets", fmt["summary_header"])
        for idx, status in enumerate([
            "Worse than Limit", "Better than Limit", "No Fuel Feed-in",
            "No Limit", "Non Running"
        ]):
            sheet.write(summary_row + 1 + idx, 0, status, fmt["summary_cell"])
            sheet.write_number(
                summary_row + 1 + idx, 1,
                summary.get(status, 0),
                fmt["summary_cell"],
            )

        for col, width in enumerate([28, 22, 24, 14, 18, 16, 16, 14, 22]):
            sheet.set_column(col, col, width)
        sheet.freeze_panes(4, 0)
        sheet.autofilter(3, 0, max(3, 3 + len(rows)), 8)

        workbook.close()
        return self._download("fuel_consumption_report.xlsx", output)

    # ------------------------------------------------------------------
    # 3. DAILY LOGSHEET / DPR
    # ------------------------------------------------------------------

    def _export_daily_log(self):
        Log = self.env["fleet.log.sheet"]
        logs = Log.search([
            ("date", ">=", self.date_from),
            ("date", "<=", self.date_to),
            ("vehicle_id", "in", self.env["fleet.vehicle"].search(
                self._vehicle_domain()
            ).ids),
        ], order="date, vehicle_id, id")

        output, workbook = self._new_workbook(
            "Daily Progress Report - Digital Logsheet"
        )
        fmt = self._formats(workbook)
        sheet = workbook.add_worksheet("Daily Logsheet")

        sheet.merge_range("A1:O1", "DAILY PROGRESS REPORT (DPR) / DIGITAL LOGSHEET", fmt["title"])
        sheet.merge_range(
            "A2:O2",
            f"Period: {self._format_date(self.date_from)} to "
            f"{self._format_date(self.date_to)} | All Selected Sites",
            fmt["subtitle"],
        )

        headers = [
            "Date", "Shift", "Asset Name (Code)", "Asset Type", "Site",
            "Counterlog (Hrs)", "Counterlog (KM)", "Fuel Feed-in (Ltr)",
            "Downtime (Hrs)", "Defect Code", "Productivity", "Task / SCS",
            "Operator Name", "Engagement Time", "Remarks",
        ]
        for col, header in enumerate(headers):
            sheet.write(3, col, header, fmt["header"])

        for row_no, log in enumerate(logs, start=4):
            values = [
                log.date,
                log.shift or "",
                f"{log.vehicle_id.name or ''} ({log.vehicle_id.license_plate or ''})",
                log.vehicle_id.asset_type or "",
                log.project_id.name or "",
                log.running_hours or 0.0,
                log.closing_odometer or 0.0,
                log.fuel_issued or 0.0,
                log.downtime_hours or 0.0,
                log.defect_code or "",
                log.productivity or 0.0,
                log.task_scs or "",
                log.operator_id.name or "",
                log.running_hours or 0.0,
                log.remarks or "",
            ]

            for col, value in enumerate(values):
                if col == 0:
                    sheet.write(row_no, col, value or "", fmt["date"])
                elif col in (5, 6, 7, 8, 10, 13):
                    sheet.write_number(row_no, col, value or 0.0, fmt["number"])
                else:
                    sheet.write(row_no, col, value or "", fmt["cell"])

        for col, width in enumerate([
            14, 12, 28, 22, 24, 16, 16, 18, 16,
            14, 16, 30, 24, 18, 40,
        ]):
            sheet.set_column(col, col, width)
        sheet.freeze_panes(4, 0)
        sheet.autofilter(3, 0, max(3, 3 + len(logs)), 14)

        workbook.close()
        return self._download("daily_progress_report.xlsx", output)
