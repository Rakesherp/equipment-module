/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class WorkshopDashboard extends Component {
    static template = "workshop_management.WorkshopDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.state = useState({
            loading: true,
            data: null,
            workshopId: false,
        });

        onWillStart(async () => {
            await this.loadDashboard();
        });
    }

    async loadDashboard() {
        this.state.loading = true;
        this.state.data = await this.orm.call(
            "workshop.job.sheet",
            "get_workshop_dashboard_data",
            [this.state.workshopId || false]
        );
        this.state.loading = false;
    }

    onWorkshopChange = async (ev) => {
        const value = ev.target.value;
        this.state.workshopId = value ? parseInt(value, 10) : false;
        await this.loadDashboard();
    }

    refresh = async () => {
        await this.loadDashboard();
    }

    open(model, domain = [], name = "Workshop") {
        this.action.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: model,
            views: [[false, "list"], [false, "form"]],
            domain,
        });
    }

    openJobState = (state) => {
        const domain = [["state", "=", state]];
        if (this.state.workshopId) {
            domain.push(["workshop_id", "=", this.state.workshopId]);
        }
        this.open("workshop.job.sheet", domain, "Job Sheets");
    }

    openWorkOrders = (state) => {
        const domain = [["state", "=", state]];
        if (this.state.workshopId) {
            domain.push(["workshop_id", "=", this.state.workshopId]);
        }
        this.open("workshop.work.order", domain, "Work Orders");
    }

    openSpare = (model, state, title) => {
        const domain = [["state", "=", state]];
        if (this.state.workshopId) {
            domain.push(["workshop_id", "=", this.state.workshopId]);
        }
        this.open(model, domain, title);
    }

    openAllJobs = () => {
        const domain = [];
        if (this.state.workshopId) {
            domain.push(["workshop_id", "=", this.state.workshopId]);
        }
        this.open("workshop.job.sheet", domain, "Job Sheets");
    }

    maxValue(items) {
        return Math.max(1, ...(items || []).map((item) => item.value || 0));
    }

    barWidth(value, items) {
        return `${Math.round(((value || 0) / this.maxValue(items)) * 100)}%`;
    }

    statusClass(state) {
        return `ws-status ws-status-${state || "draft"}`;
    }

    formatNumber(value) {
        return new Intl.NumberFormat().format(value || 0);
    }
}

registry.category("actions").add("workshop_dashboard", WorkshopDashboard);
