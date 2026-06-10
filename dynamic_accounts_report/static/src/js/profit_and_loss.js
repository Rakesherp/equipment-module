/** @odoo-module **/
const { Component } = owl;
const now = new Date();
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useRef, useState } from "@odoo/owl";
import { BlockUI } from "@web/core/ui/block_ui";
import { download } from "@web/core/network/download";
const actionRegistry = registry.category("actions");

class ProfitAndLoss extends owl.Component {
    async setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.posted = useRef('posted');
        this.period = useRef('periods');
        this.period_year = useRef('period_year');
        this.draft = useRef('draft');
        this.state = useState({
            data: null,
            filter_data: null,
            year: [now.getFullYear()],
            comparison: false,
            comparison_type: null,
            // NEW: fleet filter state
            fleet_project_id: null,
            fleet_project_name: null,
            fleet_ref_project_id: null,
            fleet_ref_project_name: null,
            fleet_asset: null,
            fleet_ref_asset: null,
        });
        this.wizard_id = await this.orm.call("dynamic.balance.sheet.report", "create", [{}]) | null;
        this.load_data(self.initial_render = true);
    }

    async load_data() {
        var self = this;
        var action_title = self.props.action.display_name;
        try {
            let data = await self.orm.call(
                "dynamic.balance.sheet.report", "view_report",
                [this.wizard_id, this.state.comparison, this.state.comparison_type]
            );
            self.state.data = data[0];
            self.state.datas = data[2];
            self.state.filter_data = data[1];
            self.state.title = action_title;
        } catch (el) {
            window.location.href;
        }
    }

    async print_pdf(ev) {
        ev.preventDefault();
        var self = this;
        let data = await self.orm.call(
            "dynamic.balance.sheet.report", "view_report",
            [this.wizard_id, this.state.comparison, this.state.comparison_type]
        );
        self.state.data = data[0];
        self.state.datas = data[2];
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.profit_loss',
            'report_file': 'dynamic_accounts_report.profit_loss',
            'data': { 'data': self.state, 'report_name': self.props.action.display_name },
            'display_name': self.props.action.display_name,
        });
    }

    async print_xlsx(ev) {
        var self = this;
        let data = await self.orm.call(
            "dynamic.balance.sheet.report", "view_report",
            [this.wizard_id, this.state.comparison, this.state.comparison_type]
        );
        self.state.data = data[0];
        self.state.datas = data[2];
        BlockUI;
        await download({
            url: '/xlsx_report',
            data: {
                'model': 'dynamic.balance.sheet.report',
                'data': JSON.stringify(self.state),
                'output_format': 'xlsx',
                'report_action': self.props.action.xml_id,
                'report_name': self.props.action.display_name,
            },
            complete: () => {},
            error: (error) => self.call('crash_manager', 'rpc_error', error),
        });
    }

    async apply_journal(ev) {
        self = this;
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter');
        } else {
            ev.target.classList.add('selected-filter');
        }
        this.filter = { 'journal_ids': ev.target.querySelector('span').textContent };
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        ev.delegateTarget.querySelector('.code').innerHTML = res[0].journal_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    async apply_account(ev) {
        self = this;
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter');
        } else {
            ev.target.classList.add('selected-filter');
        }
        this.filter = { 'account_ids': ev.target.querySelector('span').textContent };
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        ev.delegateTarget.querySelector('.account').innerHTML = res[0].account_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    async show_gl(ev) {
        return this.action.doAction({
            type: 'ir.actions.client',
            name: 'General Ledger',
            tag: 'gen_l',
        });
    }

    async apply_analytic_accounts(ev) {
        self = this;
        if (ev.target.classList.contains("selected-filter")) {
            ev.target.classList.remove('selected-filter');
        } else {
            ev.target.classList.add('selected-filter');
        }
        this.filter = { 'analytic_ids': ev.target.querySelector('span').textContent };
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        ev.delegateTarget.querySelector('.analytic').innerHTML = res[0].analytic_ids;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    async apply_entries(ev) {
        self = this;
        ev.target.classList.add('selected-filter');
        if (ev.target.value == 'draft') {
            this.posted.el.classList.remove('selected-filter');
        } else {
            this.draft.el.classList.remove('selected-filter');
        }
        this.filter = { 'target': ev.target.value };
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        ev.delegateTarget.querySelector('.target').innerHTML = res[0].target_move;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    async unfoldAll(ev) {
        if (!ev.target.classList.contains("selected-filter")) {
            for (var i = 0; i < this.tbody.el.children.length; i++)
                this.tbody.el.children[i].classList.add('show');
            ev.target.classList.add("selected-filter");
        } else {
            for (var i = 0; i < this.tbody.el.children.length; i++)
                this.tbody.el.children[i].classList.remove('show');
            ev.target.classList.remove("selected-filter");
        }
    }

    async apply_date(ev) {
        self = this;
        if (ev.target.name === 'start_date') {
            this.filter = { ...this.filter, date_from: ev.target.value };
        } else if (ev.target.name === 'end_date') {
            this.filter = { ...this.filter, date_to: ev.target.value };
        } else {
            this.filter = ev.target.attributes["data-value"].value;
        }
        let res = await self.orm.call("dynamic.balance.sheet.report", "filter", [this.wizard_id, this.filter]);
        self.initial_render = false;
        this.load_data(this.initial_render);
    }

    // ── NEW: Fleet filter handler ─────────────────────────────────────────

    async apply_fleet_filter(ev) {
        /**
         * Applies a fleet dimension filter (project, ref project,
         * asset or ref asset) by writing to the transient record
         * then reloading the report data.
         */
        const name = ev.target.name;
        const value = ev.target.value;
        const sel = ev.target;
        let filter_vals = {};

        if (name === 'fleet_project_id') {
            const name_text = value ? sel.options[sel.selectedIndex].text : null;
            this.state.fleet_project_id = value ? parseInt(value) : null;
            this.state.fleet_project_name = name_text;
            filter_vals = { 'fleet_project_id': value || null };
        } else if (name === 'fleet_ref_project_id') {
            const name_text = value ? sel.options[sel.selectedIndex].text : null;
            this.state.fleet_ref_project_id = value ? parseInt(value) : null;
            this.state.fleet_ref_project_name = name_text;
            filter_vals = { 'fleet_ref_project_id': value || null };
        } else if (name === 'fleet_asset') {
            this.state.fleet_asset = value || null;
            filter_vals = { 'fleet_asset': value || null };
        } else if (name === 'fleet_ref_asset') {
            this.state.fleet_ref_asset = value || null;
            filter_vals = { 'fleet_ref_asset': value || null };
        }

        // Write fleet filter to the transient record
        await this.orm.call("dynamic.balance.sheet.report", "filter",
                            [this.wizard_id, filter_vals]);
        // Reload report with updated filters
        self = this;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    async clear_fleet_filters() {
        this.state.fleet_project_id = null;
        this.state.fleet_project_name = null;
        this.state.fleet_ref_project_id = null;
        this.state.fleet_ref_project_name = null;
        this.state.fleet_asset = null;
        this.state.fleet_ref_asset = null;
        await this.orm.call("dynamic.balance.sheet.report", "filter",
            [this.wizard_id, {
                'fleet_project_id': null,
                'fleet_ref_project_id': null,
                'fleet_asset': null,
                'fleet_ref_asset': null,
            }]);
        self = this;
        self.initial_render = false;
        self.load_data(self.initial_render);
    }

    onPeriodChange(ev) { this.period_year.el.value = ev.target.value; }
    onPeriodYearChange(ev) { this.period.el.value = ev.target.value; }

    async applyComparisonPeriod() {
        this.state.comparison = this.period.el.value;
        this.state.comparison_type = "month";
        let monthNamesShort = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
        let res = await this.orm.call("dynamic.balance.sheet.report", "comparison_filter",
                                      [this.wizard_id, this.state.comparison]);
        this.state.year = [monthNamesShort[now.getMonth()] + '  ' + now.getFullYear()];
        for (var i = 0; i < res.length; i++) {
            const d = new Date(res[i]['date_to']);
            this.state.year.push(monthNamesShort[d.getMonth()] + '  ' + d.getFullYear());
        }
        this.load_data(self.initial_render);
    }

    sumGrossProfit(op_inc, cor) {
        return parseFloat(op_inc) + parseFloat(cor.replace(/,/g, ''));
    }

    async applyComparisonYear() {
        this.state.comparison = this.period_year.el.value;
        this.state.comparison_type = "year";
        let res = await this.orm.call("dynamic.balance.sheet.report", "comparison_filter_year",
                                      [this.wizard_id, this.state.comparison]);
        this.state.year = [now.getFullYear()];
        for (var i = 0; i < res.length; i++) {
            this.state.year.push(new Date(res[i]['date_to']).getFullYear());
        }
        this.load_data(self.initial_render);
    }

    apply_comparison() {
        this.state.comparison = false;
        this.state.comparison_type = null;
        this.state.year = [now.getFullYear()];
    }
}

ProfitAndLoss.template = 'dfr_template_new';
actionRegistry.add("dfr_n", ProfitAndLoss);