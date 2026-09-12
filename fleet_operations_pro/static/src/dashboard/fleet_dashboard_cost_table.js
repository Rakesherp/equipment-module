/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { FleetDashboard } from "./fleet_dashboard";
import { useState, onWillStart } from "@odoo/owl";

patch(FleetDashboard.prototype, {
    setup() {
        super.setup(...arguments);

        this.costTableState = useState({
            rows: [],
            loading: true,
            currency_symbol: "",
            currency_code: "",
        });

        onWillStart(async () => {
            await this._loadVehicleCostTable();
        });
    },

    async _loadVehicleCostTable() {
        this.costTableState.loading = true;
        try {
            const rows = await this.orm.call(
                "fleet.dashboard",
                "get_vehicle_cost_table_data",
                [],
                { limit: 15 }
            );

            this.costTableState.rows = rows || [];

            if (this.costTableState.rows.length) {
                const first = this.costTableState.rows[0];
                this.costTableState.currency_symbol = first.currency_symbol || "";
                this.costTableState.currency_code = first.currency_code || "";
            }
        } catch (error) {
            console.error("Failed to load vehicle cost table:", error);
            this.costTableState.rows = [];
        } finally {
            this.costTableState.loading = false;
        }
    },

    async refreshCostTable() {
        await this._loadVehicleCostTable();
    },

    getCostTableTotals() {
        const rows = this.costTableState.rows || [];
        return rows.reduce((totals, row) => {
            totals.wo_spare_parts_cost += Number(row.wo_spare_parts_cost || 0);
            totals.maint_cost += Number(row.maint_cost || 0);
            totals.log_cost += Number(row.log_cost || 0);
            totals.fuel_qty += Number(row.fuel_qty || 0);
            totals.fuel_cost += Number(row.fuel_cost || 0);
            totals.distance_km += Number(row.distance_km || 0);
            totals.total_cost += Number(row.total_cost || 0);
            return totals;
        }, {
            wo_spare_parts_cost: 0,
            maint_cost: 0,
            log_cost: 0,
            fuel_qty: 0,
            fuel_cost: 0,
            distance_km: 0,
            total_cost: 0,
        });
    },

    formatCurrency(value) {
        const amount = Number(value || 0);
        const currency = (
            this.costTableState.currency_code ||
            this.state.data?.meta?.currency_code ||
            "INR"
        );

        if (!Number.isFinite(amount)) {
            return "0.00";
        }

        try {
            return new Intl.NumberFormat(undefined, {
                style: "currency",
                currency,
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            }).format(amount);
        } catch {
            return `${this.costTableState.currency_symbol || ""}${amount.toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            })}`;
        }
    },

    openVehicleCostReport() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Vehicle Cost Report",
            res_model: "fleet.vehicle.cost.report",
            view_mode: "pivot,list,graph",
            views: [
                [false, "pivot"],
                [false, "list"],
                [false, "graph"],
            ],
        });
    },
});
