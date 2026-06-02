/** @odoo-module **/
/**
 * fleet_dashboard_cost_table.js
 * ================================
 * Extends the existing FleetDashboard OWL component to add a
 * "Vehicle Cost Summary" table section on the dashboard.
 *
 * Drop this file into:
 *   fleet_operations_pro/static/src/dashboard/
 * and register it in __manifest__.py assets → web.assets_backend.
 */

import { patch } from "@web/core/utils/patch";
import { FleetDashboard } from "./fleet_dashboard";
import { useState, onWillStart } from "@odoo/owl";

patch(FleetDashboard.prototype, {

    /**
     * Extend setup() to initialise cost table state and load data.
     * We use a separate state key so the existing dashboard state is untouched.
     */
    setup() {
        // Call the original setup first
        super.setup(...arguments);

        // Add cost-table state
        this.costTableState = useState({
            rows: [],
            loading: true,
            currency_symbol: '',
        });

        // Load cost table alongside the main dashboard load
        onWillStart(async () => {
            await this._loadVehicleCostTable();
        });
    },

    /**
     * Load vehicle cost summary from the Python model helper.
     */
    async _loadVehicleCostTable() {
        this.costTableState.loading = true;
        try {
            const rows = await this.orm.call(
                "fleet.dashboard",
                "get_vehicle_cost_table_data",
                [],
                { limit: 15 }
            );
            this.costTableState.rows = rows;

            // Grab currency symbol from company (best effort)
            try {
                const company = await this.orm.call(
                    "res.company",
                    "read",
                    [[this.env.session?.company_id || 1], ["currency_id"]]
                );
                const currencyId = company?.[0]?.currency_id?.[0];
                if (currencyId) {
                    const currency = await this.orm.read(
                        "res.currency",
                        [currencyId],
                        ["symbol"]
                    );
                    this.costTableState.currency_symbol = currency?.[0]?.symbol || "";
                }
            } catch (_) {
                // non-critical
            }
        } catch (err) {
            console.error("Failed to load vehicle cost table:", err);
        } finally {
            this.costTableState.loading = false;
        }
    },

    /**
     * Refresh the cost table (can be wired to a Refresh button).
     */
    async refreshCostTable() {
        await this._loadVehicleCostTable();
    },

    /**
     * Format a number as a monetary string.
     */
    formatCurrency(value) {
        const sym = this.costTableState.currency_symbol || "";
        return `${sym} ${(value || 0).toLocaleString("en-IN", {
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        })}`;
    },

    /**
     * Navigate to the full Vehicle Cost Report (pivot view).
     */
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
