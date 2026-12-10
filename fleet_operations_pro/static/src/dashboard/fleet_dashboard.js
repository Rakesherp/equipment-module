/** @odoo-module **/

import { registry } from "@web/core/registry";
import { Component, onWillStart, useState } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";

export class FleetDashboard extends Component {
    setup() {
        this.orm = useService("orm");
        this.notification = useService("notification");
        this.action = useService("action");

        this.state = useState({
            data: null,
            loading: true,
            lastUpdated: null,
            activeTab: "overview",
            projectId: false,
        });

        // Vehicle cost table state is part of the main dashboard component.
        // Keeping it here avoids patching FleetDashboard.setup() from a second
        // JS module, which can cause Owl lifecycle/rendering issues.
        this.costTableState = useState({
            rows: [],
            loading: true,
            currency_symbol: "",
            currency_code: "",
        });

        onWillStart(async () => {
            // Dashboard data and cost-table data are independent.
            // A cost-table failure must not prevent the main dashboard from rendering.
            await Promise.allSettled([
                this.loadDashboardData(),
                this._loadVehicleCostTable(),
            ]);
        });
    }

    async loadDashboardData() {
        this.state.loading = true;
        try {
            const data = await this.orm.call(
                "fleet.dashboard",
                "get_dashboard_data",
                [this.state.projectId || false]
            );

            this.processDashboardData(data);
            this.state.lastUpdated = new Date();
        } catch (error) {
            console.error("Error loading fleet dashboard data:", error);
            this.notification.add(
                "Failed to load dashboard data. Please try again.",
                { type: "danger" }
            );
        } finally {
            this.state.loading = false;
        }
    }

    processDashboardData(data) {
        data = data || {};
        data.kpis = data.kpis || {};
        data.charts = data.charts || {};
        data.alerts = data.alerts || {};
        data.meta = data.meta || {};

        const totalVehicles = Number(data.kpis.total_vehicles || 0);
        const totalCosts = Number(data.kpis.total_costs || 0);

        // Add presentation-only percentages. All underlying values come from
        // the backend; there are no generated/mock metrics here.
        data.charts.vehicle_by_status = (
            data.charts.vehicle_by_status || []
        ).map((item) => ({
            ...item,
            percentage: totalVehicles
                ? Math.round((Number(item.value || 0) / totalVehicles) * 100)
                : 0,
        }));

        data.charts.vehicle_by_category = (
            data.charts.vehicle_by_category || []
        ).map((item) => ({
            ...item,
            percentage: totalVehicles
                ? Math.round((Number(item.value || 0) / totalVehicles) * 100)
                : 0,
        }));

        data.charts.cost_by_category = (
            data.charts.cost_by_category || []
        ).map((item) => ({
            ...item,
            percentage: totalCosts
                ? Math.round((Number(item.value || 0) / totalCosts) * 100)
                : 0,
        }));

        data.charts.top_cost_vehicles = (
            data.charts.top_cost_vehicles || []
        ).map((item) => ({
            ...item,
            percentage: Number(item.percentage || 0),
        }));

        data.alerts.expiring_cert_details = (
            data.alerts.expiring_cert_details || []
        ).map((cert) => {
            const expiryDate = this.parseDateOnly(cert.expiry_date);
            const today = this.parseDateOnly(
                new Date().toISOString().slice(0, 10)
            );
            const daysLeft = expiryDate
                ? Math.ceil((expiryDate - today) / 86400000)
                : 0;

            return {
                ...cert,
                days_left: Math.max(daysLeft, 0),
                status: daysLeft <= 0
                    ? "Expired"
                    : daysLeft <= 30
                        ? "Expiring Soon"
                        : "Upcoming",
                status_class: daysLeft <= 0
                    ? "danger"
                    : daysLeft <= 30
                        ? "warning"
                        : "info",
            };
        });

        data.alerts.upcoming_maintenance = (
            data.alerts.upcoming_maintenance || []
        ).map((maintenance) => ({
            ...maintenance,
            overdue: Boolean(maintenance.overdue),
            due_date: maintenance.due_date || "",
            days_until_due: Number(maintenance.days_until_due || 0),
            units_until_due: Number(maintenance.units_until_due || 0),
            odometer_due: Number(maintenance.odometer_due || 0),
            current_odometer: Number(maintenance.current_odometer || 0),
        }));

        this.state.data = data;
    }

    parseDateOnly(value) {
        if (!value) {
            return null;
        }
        const [year, month, day] = String(value).split("-").map(Number);
        if (!year || !month || !day) {
            return null;
        }
        return new Date(year, month - 1, day);
    }

    async _loadVehicleCostTable() {
        this.costTableState.loading = true;
        try {
            const rows = await this.orm.call(
                "fleet.dashboard",
                "get_vehicle_cost_table_data",
                [],
                { limit: 15, project_id: this.state.projectId || false }
            );

            this.costTableState.rows = Array.isArray(rows) ? rows : [];

            if (this.costTableState.rows.length) {
                const first = this.costTableState.rows[0] || {};
                this.costTableState.currency_symbol = first.currency_symbol || "";
                this.costTableState.currency_code = first.currency_code || "";
            }
        } catch (error) {
            console.error("Failed to load vehicle cost table:", error);
            this.costTableState.rows = [];
        } finally {
            this.costTableState.loading = false;
        }
    }

    async refreshCostTable() {
        await this._loadVehicleCostTable();
    }

    getCostTableTotal(field) {
        return (this.costTableState.rows || []).reduce(
            (total, row) => total + Number(row?.[field] || 0),
            0
        );
    }

    formatCostCurrency(value) {
        const amount = Number(value || 0);
        const currency =
            this.costTableState.currency_code ||
            this.state.data?.meta?.currency_code ||
            "INR";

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
            return `${this.costTableState.currency_symbol || ""}${amount.toLocaleString(
                undefined,
                { minimumFractionDigits: 2, maximumFractionDigits: 2 }
            )}`;
        }
    }

    onProjectChange(ev) {
        const value = ev.target.value;
        this.state.projectId = value ? parseInt(value, 10) : false;
        this.refresh();
    }

    openDrill(key) {
        const drill = this.state.data?.drill?.[key];
        if (!drill?.model) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            name: drill.name || "Fleet",
            res_model: drill.model,
            views: [[false, "list"], [false, "form"]],
            domain: drill.domain || [],
        });
    }

    onDrillClick(ev) {
        this.openDrill(ev.currentTarget.dataset.drill);
    }

    openRecord(model, resId) {
        if (!model || !resId) {
            return;
        }
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: model,
            res_id: resId,
            views: [[false, "form"]],
        });
    }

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
    }

    async refresh() {
        await Promise.allSettled([
            this.loadDashboardData(),
            this._loadVehicleCostTable(),
        ]);
        this.notification.add("Dashboard refreshed.", { type: "success" });
    }

    setActiveTab(tab) {
        this.state.activeTab = tab;
    }

    formatCurrency(value) {
        const amount = Number(value || 0);
        const currency = this.state.data?.meta?.currency_code || "INR";

        if (!Number.isFinite(amount)) {
            return "0.00";
        }

        // Keep the currency formatting locale-aware.  We intentionally avoid
        // hard-coding USD because the Odoo company currency is configurable.
        try {
            return new Intl.NumberFormat(undefined, {
                style: "currency",
                currency,
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
                notation: Math.abs(amount) >= 100000
                    ? "compact"
                    : "standard",
            }).format(amount);
        } catch {
            const symbol = this.state.data?.meta?.currency_symbol || "";
            return `${symbol}${amount.toLocaleString(undefined, {
                minimumFractionDigits: 2,
                maximumFractionDigits: 2,
            })}`;
        }
    }

    formatCompactNumber(value) {
        const amount = Number(value || 0);
        if (!Number.isFinite(amount)) {
            return "0";
        }
        return new Intl.NumberFormat(undefined, {
            notation: "compact",
            maximumFractionDigits: 1,
        }).format(amount);
    }

    formatNumber(value, decimals = 2) {
        const amount = Number(value || 0);
        if (!Number.isFinite(amount)) {
            return "0";
        }
        return amount.toLocaleString(undefined, {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        });
    }

    formatDate(dateString) {
        if (!dateString) {
            return "";
        }

        // Dashboard dates are Odoo date-only values.  Parsing them as local
        // dates avoids the UTC-minus-one-day issue common in browser UIs.
        const date = this.parseDateOnly(dateString);
        if (!date) {
            return dateString;
        }

        return date.toLocaleDateString(undefined, {
            year: "numeric",
            month: "short",
            day: "numeric",
        });
    }

    getTimeAgo(dateValue) {
        if (!dateValue) {
            return "";
        }

        const date = dateValue instanceof Date
            ? dateValue
            : new Date(dateValue);
        const seconds = Math.max(
            0,
            Math.floor((Date.now() - date.getTime()) / 1000)
        );

        if (seconds < 60) {
            return "Just now";
        }

        const minutes = Math.floor(seconds / 60);
        if (minutes < 60) {
            return `${minutes} minute${minutes === 1 ? "" : "s"} ago`;
        }

        const hours = Math.floor(minutes / 60);
        if (hours < 24) {
            return `${hours} hour${hours === 1 ? "" : "s"} ago`;
        }

        const days = Math.floor(hours / 24);
        if (days < 30) {
            return `${days} day${days === 1 ? "" : "s"} ago`;
        }

        const months = Math.floor(days / 30);
        if (months < 12) {
            return `${months} month${months === 1 ? "" : "s"} ago`;
        }

        const years = Math.floor(days / 365);
        return `${years} year${years === 1 ? "" : "s"} ago`;
    }

    getMaintenanceBadgeClass(maintenance) {
        if (maintenance.overdue) {
            return "danger";
        }
        if (
            maintenance.days_until_due >= 0 &&
            maintenance.days_until_due <= 7
        ) {
            return "warning";
        }
        return "info";
    }
}

FleetDashboard.template = "fleet_operations_pro.Dashboard";

registry.category("actions").add("fleet_dashboard", FleetDashboard);
