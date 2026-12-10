# -*- coding: utf-8 -*-

from odoo import models, fields, api, tools


class FleetVehicleCostReport(models.Model):
    """
    Vehicle Related Details Cost Report
    =====================================
    Aggregates all cost components per vehicle:
      1. Work Order Spare Parts (workshop.work.order + workshop.work.order.line)
      2. Maintenance Work Orders (fleet.maintenance)
      3. Log Sheets (fleet.log.sheet)
      4. Fuel Cost (fleet.fuel.log)

    Exposed as pivot / list view in the Reporting menu and as a
    table section in the Fleet Dashboard.
    """

    _name = 'fleet.vehicle.cost.report'
    _description = 'Vehicle Cost Detail Report'
    _auto = False
    _rec_name = 'vehicle_id'
    _order = 'vehicle_id, date desc'

    # ─────────────────────────────────────────────
    # DIMENSIONS
    # ─────────────────────────────────────────────
    vehicle_id = fields.Many2one('fleet.vehicle', string='Vehicle', readonly=True)
    license_plate = fields.Char(string='License Plate', readonly=True)
    category_id = fields.Many2one('fleet.vehicle.category', string='Category', readonly=True)
    project_id = fields.Many2one('project.project', string='Project', readonly=True)
    company_id = fields.Many2one('res.company', string='Company', readonly=True)
    currency_id = fields.Many2one('res.currency', string='Currency', readonly=True)

    date = fields.Date(string='Date', readonly=True)
    month = fields.Char(string='Month', readonly=True)
    year = fields.Integer(string='Year', readonly=True)

    # ─────────────────────────────────────────────
    # COST COMPONENTS
    # ─────────────────────────────────────────────
    work_order_spare_parts_cost = fields.Monetary(
        string='Work Order Spare Parts Cost',
        readonly=True, currency_field='currency_id',
    )
    maintenance_work_order_cost = fields.Monetary(
        string='Maintenance Work Order Cost',
        readonly=True, currency_field='currency_id',
    )
    log_sheet_rent_cost = fields.Monetary(
        string='Log Sheet Rent Cost',
        readonly=True, currency_field='currency_id',
    )
    fuel_cost = fields.Monetary(
        string='Fuel Cost',
        readonly=True, currency_field='currency_id',
    )
    total_cost = fields.Monetary(
        string='Total Cost',
        readonly=True, currency_field='currency_id',
    )

    # ─────────────────────────────────────────────
    # OPERATIONAL METRICS
    # ─────────────────────────────────────────────
    fuel_quantity = fields.Float(string='Fuel Qty (L)', readonly=True, digits=(10, 2))
    distance_travelled = fields.Float(string='Distance (km)', readonly=True, digits=(10, 2))
    running_hours = fields.Float(string='Running Hours', readonly=True, digits=(10, 2))
    work_order_count = fields.Integer(string='Work Orders', readonly=True)
    maintenance_count = fields.Integer(string='Maintenance Orders', readonly=True)
    log_sheet_count = fields.Integer(string='Log Sheets', readonly=True)
    fuel_log_count = fields.Integer(string='Fuel Entries', readonly=True)
    cost_per_km = fields.Float(string='Cost/km', readonly=True, digits=(10, 3))

    # ─────────────────────────────────────────────
    # SQL VIEW
    # ─────────────────────────────────────────────

    def _workshop_tables_ready(self):
        """Workshop is installed after this module, so its tables may be absent."""
        self.env.cr.execute(
            """
            SELECT to_regclass('workshop_work_order') IS NOT NULL
               AND to_regclass('workshop_work_order_line') IS NOT NULL
            """
        )
        return bool(self.env.cr.fetchone()[0])

    def _wo_costs_subquery(self, include_workshop):
        if not include_workshop:
            # Same column types as the real aggregate, zero rows.
            return """
                SELECT
                    NULL::integer          AS vehicle_id,
                    NULL::date             AS date,
                    NULL::double precision AS wo_spare_parts_cost,
                    NULL::bigint           AS wo_count
                WHERE FALSE
            """
        return """
            SELECT
                wo.vehicle_id                              AS vehicle_id,
                DATE(COALESCE(wo.start_date, NOW()))       AS date,
                SUM(COALESCE(wol.subtotal, 0))             AS wo_spare_parts_cost,
                COUNT(DISTINCT wo.id)                      AS wo_count
            FROM workshop_work_order wo
            LEFT JOIN workshop_work_order_line wol ON wol.work_order_id = wo.id
            WHERE wo.vehicle_id IS NOT NULL
              AND wo.state NOT IN ('cancel')
            GROUP BY wo.vehicle_id, DATE(COALESCE(wo.start_date, NOW()))
        """

    def init(self):
        self._create_cost_report_view()

    def _create_cost_report_view(self, include_workshop=None):
        """Build the report view.

        ``include_workshop=False`` is used while uninstalling Workshop, before
        its tables are dropped. A view that still references those tables is
        removed by PostgreSQL CASCADE and the report disappears.
        """
        if include_workshop is None:
            include_workshop = self._workshop_tables_ready()
        tools.drop_view_if_exists(self.env.cr, 'fleet_vehicle_cost_report')
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW fleet_vehicle_cost_report AS (

            /* ──────────────────────────────────────────────────────────────
               CTE 1: Work Order Spare Parts
               Source: workshop.work.order joined with workshop.work.order.line
               Aggregated per vehicle per date (work order start date).
               Empty until Workshop Equipment Management is installed.
            ────────────────────────────────────────────────────────────── */
            WITH wo_costs AS (
                {wo_costs}
            ),

            /* ──────────────────────────────────────────────────────────────
               CTE 2: Maintenance Work Orders
               Source: fleet.maintenance (fleet_maintenance table)
            ────────────────────────────────────────────────────────────── */
            maint_costs AS (
                SELECT
                    m.vehicle_id                              AS vehicle_id,
                    m.date                                    AS date,
                    SUM(COALESCE(m.cost, 0))                  AS maint_cost,
                    COUNT(m.id)                               AS maint_count
                FROM fleet_maintenance m
                WHERE m.vehicle_id IS NOT NULL
                  AND m.state NOT IN ('cancelled')
                GROUP BY m.vehicle_id, m.date
            ),

            /* ──────────────────────────────────────────────────────────────
               CTE 3: Log Sheets
               Source: fleet.log.sheet (fleet_log_sheet table)
               rent_amount = daily asset rent cost recorded on log sheet
            ────────────────────────────────────────────────────────────── */
            log_costs AS (
                SELECT
                    ls.vehicle_id                             AS vehicle_id,
                    ls.date                                   AS date,
                    SUM(COALESCE(ls.rent_amount, 0))          AS log_rent_cost,
                    SUM(COALESCE(ls.distance_travelled, 0))   AS distance_km,
                    SUM(COALESCE(ls.running_hours, 0))        AS run_hours,
                    COUNT(ls.id)                              AS log_count
                FROM fleet_log_sheet ls
                WHERE ls.vehicle_id IS NOT NULL
                  AND ls.state IN ('confirmed', 'done')
                GROUP BY ls.vehicle_id, ls.date
            ),

            /* ──────────────────────────────────────────────────────────────
               CTE 4: Fuel Logs
               Source: fleet.fuel.log (fleet_fuel_log table)
            ────────────────────────────────────────────────────────────── */
            fuel_costs AS (
                SELECT
                    f.vehicle_id                              AS vehicle_id,
                    f.date                                    AS date,
                    SUM(COALESCE(f.total_cost, 0))            AS fuel_cost,
                    SUM(COALESCE(f.quantity, 0))              AS fuel_qty,
                    COUNT(f.id)                               AS fuel_count
                FROM fleet_fuel_log f
                WHERE f.vehicle_id IS NOT NULL
                GROUP BY f.vehicle_id, f.date
            ),

            /* ──────────────────────────────────────────────────────────────
               CTE 5: Union all dates per vehicle to get the date spine
            ────────────────────────────────────────────────────────────── */
            date_spine AS (
                SELECT vehicle_id, date FROM wo_costs
                UNION
                SELECT vehicle_id, date FROM maint_costs
                UNION
                SELECT vehicle_id, date FROM log_costs
                UNION
                SELECT vehicle_id, date FROM fuel_costs
            )

            /* ──────────────────────────────────────────────────────────────
               FINAL: Join all CTEs back to vehicle for each date
            ────────────────────────────────────────────────────────────── */
            SELECT
                /* Surrogate key: row_number over vehicle + date */
                ROW_NUMBER() OVER (ORDER BY ds.vehicle_id, ds.date) AS id,

                /* Vehicle dimensions */
                ds.vehicle_id                                        AS vehicle_id,
                v.license_plate                                      AS license_plate,
                v.category_id                                        AS category_id,
                v.project_id                                         AS project_id,
                v.company_id                                         AS company_id,
                v.currency_id                                        AS currency_id,

                /* Date dimensions */
                ds.date                                              AS date,
                TO_CHAR(ds.date, 'Mon YYYY')                         AS month,
                EXTRACT(YEAR FROM ds.date)::INTEGER                  AS year,

                /* Cost components */
                COALESCE(wc.wo_spare_parts_cost, 0)                  AS work_order_spare_parts_cost,
                COALESCE(mc.maint_cost, 0)                           AS maintenance_work_order_cost,
                COALESCE(lc.log_rent_cost, 0)                        AS log_sheet_rent_cost,
                COALESCE(fc.fuel_cost, 0)                            AS fuel_cost,
                (
                    COALESCE(wc.wo_spare_parts_cost, 0) +
                    COALESCE(mc.maint_cost, 0) +
                    COALESCE(lc.log_rent_cost, 0) +
                    COALESCE(fc.fuel_cost, 0)
                )                                                    AS total_cost,

                /* Operational metrics */
                COALESCE(fc.fuel_qty, 0)                             AS fuel_quantity,
                COALESCE(lc.distance_km, 0)                          AS distance_travelled,
                COALESCE(lc.run_hours, 0)                            AS running_hours,
                COALESCE(wc.wo_count, 0)                             AS work_order_count,
                COALESCE(mc.maint_count, 0)                          AS maintenance_count,
                COALESCE(lc.log_count, 0)                            AS log_sheet_count,
                COALESCE(fc.fuel_count, 0)                           AS fuel_log_count,

                /* Derived KPI */
                CASE
                    WHEN COALESCE(lc.distance_km, 0) > 0
                    THEN (
                        COALESCE(wc.wo_spare_parts_cost, 0) +
                        COALESCE(mc.maint_cost, 0) +
                        COALESCE(lc.log_rent_cost, 0) +
                        COALESCE(fc.fuel_cost, 0)
                    ) / lc.distance_km
                    ELSE 0
                END                                                  AS cost_per_km

            FROM date_spine ds
            JOIN fleet_vehicle v ON v.id = ds.vehicle_id
            LEFT JOIN wo_costs    wc ON wc.vehicle_id = ds.vehicle_id AND wc.date = ds.date
            LEFT JOIN maint_costs mc ON mc.vehicle_id = ds.vehicle_id AND mc.date = ds.date
            LEFT JOIN log_costs   lc ON lc.vehicle_id = ds.vehicle_id AND lc.date = ds.date
            LEFT JOIN fuel_costs  fc ON fc.vehicle_id = ds.vehicle_id AND fc.date = ds.date
        )
        """.format(wo_costs=self._wo_costs_subquery(include_workshop)))

    # ─────────────────────────────────────────────
    # DASHBOARD HELPER — called from fleet.dashboard
    # ─────────────────────────────────────────────

    @api.model
    def get_vehicle_cost_summary(self, limit=10, date_from=None, date_to=None, project_id=None):
        """
        Return aggregated cost summary per vehicle for the dashboard table.
        Returns a list of dicts sorted by total_cost desc.
        """
        where = ["v.company_id = %s"]
        params = [self.env.company.id]
        if date_from and date_to:
            where.append("r.date >= %s AND r.date <= %s")
            params.extend([date_from, date_to])
        if project_id:
            where.append("v.project_id = %s")
            params.append(project_id)
        params.append(limit)
        self.env.cr.execute("""
            SELECT
                v.id            AS vehicle_id,
                v.name          AS vehicle_name,
                v.license_plate AS license_plate,
                vc.name         AS category,
                COALESCE(SUM(r.work_order_spare_parts_cost), 0)   AS wo_spare_parts_cost,
                COALESCE(SUM(r.maintenance_work_order_cost), 0)   AS maint_cost,
                COALESCE(SUM(r.log_sheet_rent_cost), 0)           AS log_cost,
                COALESCE(SUM(r.fuel_cost), 0)                     AS fuel_cost,
                COALESCE(SUM(r.total_cost), 0)                    AS total_cost,
                COALESCE(SUM(r.distance_travelled), 0)            AS distance_km,
                COALESCE(SUM(r.fuel_quantity), 0)                 AS fuel_qty,
                CASE
                    WHEN SUM(r.distance_travelled) > 0
                    THEN SUM(r.total_cost) / SUM(r.distance_travelled)
                    ELSE 0
                END AS cost_per_km
            FROM fleet_vehicle_cost_report r
            JOIN fleet_vehicle v ON v.id = r.vehicle_id
            LEFT JOIN fleet_vehicle_category vc ON vc.id = v.category_id
            WHERE """ + " AND ".join(where) + """
            GROUP BY v.id, v.name, v.license_plate, vc.name
            ORDER BY total_cost DESC
            LIMIT %s
        """, params)
        return self.env.cr.dictfetchall()
