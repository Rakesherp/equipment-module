/** @odoo-module */
const { Component } = owl;
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { useRef, useState } from "@odoo/owl";
import { BlockUI } from "@web/core/ui/block_ui";
import { download } from "@web/core/network/download";
const actionRegistry = registry.category("actions");

class GeneralLedger extends owl.Component {
    setup() {
        super.setup(...arguments);
        this.initial_render = true;
        this.orm = useService('orm');
        this.action = useService('action');
        this.tbody = useRef('tbody');
        this.unfoldButton = useRef('unfoldButton');
        this.state = useState({
            account: null,
            account_data: null,
            account_data_list: null,
            account_total: null,
            total_debit: null,
            total_debit_display: null,
            total_credit_display: null,
            total_credit: null,
            currency: null,
            journals: null,
            selected_journal_list: [],
            analytics: null,
            selected_analytic_list: [],
            title: null,
            filter_applied: null,
            account_list: null,
            account_total_list: null,
            date_range: null,
            options: null,
            method: { 'accural': true },
            // Fleet filter state
            projects: [],
            fleet_asset_list: [],
            fleet_ref_asset_list: [],
            fleet_filters: {
                fleet_project_id: null,
                fleet_project_name: null,
                fleet_ref_project_id: null,
                fleet_ref_project_name: null,
                fleet_asset: null,
                fleet_ref_asset: null,
            },
        });
        this.load_data(self.initial_render = true);
    }

    formatNumberWithSeparators(number) {
        const parsedNumber = parseFloat(number);
        if (isNaN(parsedNumber)) return "0.00";
        return parsedNumber.toLocaleString('en-US', {
            minimumFractionDigits: 2, maximumFractionDigits: 2
        });
    }

    async load_data() {
        let account_list = [];
        let account_totals = '';
        let totalDebitSum = 0, totalCreditSum = 0;
        let currency;
        var self = this;
        var action_title = self.props.action.display_name;
        try {
            let filtered_data = await this.orm.call(
                "account.general.ledger", "get_filter_values",
                [self.state.selected_journal_list, self.state.date_range,
                 self.state.options, self.state.selected_analytic_list,
                 self.state.method, self.state.fleet_filters]);
            self.state.journals = filtered_data['journal_ids'];
            self.state.analytics = filtered_data['analytic_ids'];
            self.state.projects = filtered_data['project_ids'] || [];
            self.state.fleet_asset_list = filtered_data['fleet_asset_list'] || [];
            self.state.fleet_ref_asset_list = filtered_data['fleet_ref_asset_list'] || [];
            account_totals = filtered_data['account_totals'];

            self.state.account_data = await self.orm.call(
                "account.general.ledger", "view_report",
                [self.wizard_id, action_title]);
            for (const [index, value] of Object.entries(self.state.account_data)) {
                if (!['account_totals','journal_ids','analytic_ids',
                      'project_ids','fleet_asset_list','fleet_ref_asset_list'].includes(index)) {
                    account_list.push(index);
                } else if (index === 'journal_ids') { self.state.journals = value; }
                else if (index === 'analytic_ids') { self.state.analytics = value; }
                else if (index === 'project_ids') { self.state.projects = value; }
                else if (index === 'fleet_asset_list') { self.state.fleet_asset_list = value; }
                else if (index === 'fleet_ref_asset_list') { self.state.fleet_ref_asset_list = value; }
                else {
                    account_totals = value;
                    Object.values(account_totals).forEach(acc => {
                        currency = acc.currency_id;
                        totalDebitSum += acc.total_debit || 0;
                        acc.total_debit_display = this.formatNumberWithSeparators(acc.total_debit || 0);
                        totalCreditSum += acc.total_credit || 0;
                        acc.total_credit_display = this.formatNumberWithSeparators(acc.total_credit || 0);
                        acc.balance_display = this.formatNumberWithSeparators(acc.total_debit - acc.total_credit);
                    });
                }
            }
            self.state.account = account_list;
            self.state.account_list = account_list;
            self.state.account_data_list = self.state.account_data;
            self.state.account_total_list = account_totals;
            self.state.account_total = account_totals;
            self.state.currency = currency;
            self.state.total_debit = totalDebitSum.toFixed(2);
            self.state.total_debit_display = this.formatNumberWithSeparators(self.state.total_debit);
            self.state.total_credit = totalCreditSum.toFixed(2);
            self.state.total_credit_display = this.formatNumberWithSeparators(self.state.total_credit);
            self.state.title = action_title;
        } catch (el) { window.location.href; }
    }

    async printPdf(ev) {
        ev.preventDefault();
        var self = this;
        let totals = {
            'total_debit': this.state.total_debit || false,
            'total_debit_display': this.state.total_debit_display || false,
            'total_credit': this.state.total_credit || false,
            'total_credit_display': this.state.total_credit_display || false,
            'currency': this.state.currency || false,
        };
        return self.action.doAction({
            'type': 'ir.actions.report',
            'report_type': 'qweb-pdf',
            'report_name': 'dynamic_accounts_report.general_ledger',
            'report_file': 'dynamic_accounts_report.general_ledger',
            'data': {
                'account': self.state.account,
                'account_data': self.state.account_data,
                'total': self.state.account_total,
                'title': self.props.action.display_name,
                'filters': this.filter(),
                'grand_total': totals,
                'report_name': self.props.action.display_name,
            },
            'display_name': self.props.action.display_name,
        });
    }

    async print_xlsx() {
        var self = this;
        let totals = {
            'total_debit': this.state.total_debit,
            'total_debit_display': this.state.total_debit_display || false,
            'total_credit': this.state.total_credit,
            'total_credit_display': this.state.total_credit_display || false,
            'currency': this.state.currency,
        };
        await download({
            url: '/xlsx_report',
            data: {
                'model': 'account.general.ledger',
                'data': JSON.stringify({
                    'account': self.state.account,
                    'data': self.state.account_data,
                    'total': self.state.account_total,
                    'title': self.props.action.display_name,
                    'filters': this.filter(),
                    'grand_total': totals,
                }),
                'output_format': 'xlsx',
                'report_action': self.props.action.xml_id,
                'report_name': self.props.action.display_name,
            },
            complete: () => {},
            error: (error) => self.call('crash_manager', 'rpc_error', error),
        });
    }

    gotoJournalEntry(ev) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: 'account.move',
            res_id: parseInt(ev.target.attributes["data-id"].value, 10),
            views: [[false, "form"]], target: "current",
        });
    }

    gotoJournalItem(ev) {
        return this.action.doAction({
            type: "ir.actions.act_window", res_model: 'account.move.line',
            name: "Journal Items", views: [[false, "list"]],
            domain: [["account_id", "=", parseInt(ev.target.attributes["data-id"].value, 10)]],
            target: "current",
        });
    }

    // ── Fleet filter handlers ─────────────────────────────────────────────

    async applyFleetFilter(ev) {
        const name = ev.target.name;
        const value = ev.target.value;
        const sel = ev.target;
        if (name === 'fleet_project_id') {
            this.state.fleet_filters.fleet_project_id = value ? parseInt(value) : null;
            this.state.fleet_filters.fleet_project_name = value ? sel.options[sel.selectedIndex].text : null;
        } else if (name === 'fleet_ref_project_id') {
            this.state.fleet_filters.fleet_ref_project_id = value ? parseInt(value) : null;
            this.state.fleet_filters.fleet_ref_project_name = value ? sel.options[sel.selectedIndex].text : null;
        } else if (name === 'fleet_asset') {
            this.state.fleet_filters.fleet_asset = value || null;
        } else if (name === 'fleet_ref_asset') {
            this.state.fleet_filters.fleet_ref_asset = value || null;
        }
        await this._reloadWithFilters();
    }

    async clearFleetFilters() {
        this.state.fleet_filters = {
            fleet_project_id: null, fleet_project_name: null,
            fleet_ref_project_id: null, fleet_ref_project_name: null,
            fleet_asset: null, fleet_ref_asset: null,
        };
        await this._reloadWithFilters();
    }

    async _reloadWithFilters() {
        let account_list = [], account_totals = '';
        let totalDebitSum = 0, totalCreditSum = 0;
        this.state.account = null;
        this.state.account_data = null;
        this.state.account_total = null;

        let filtered_data = await this.orm.call(
            "account.general.ledger", "get_filter_values",
            [this.state.selected_journal_list, this.state.date_range,
             this.state.options, this.state.selected_analytic_list,
             this.state.method, this.state.fleet_filters]);

        // Update asset/ref_asset lists after filter (may narrow down)
        this.state.fleet_asset_list = filtered_data['fleet_asset_list'] || this.state.fleet_asset_list;
        this.state.fleet_ref_asset_list = filtered_data['fleet_ref_asset_list'] || this.state.fleet_ref_asset_list;

        for (let index in filtered_data) {
            const value = filtered_data[index];
            if (!['account_totals','journal_ids','analytic_ids',
                  'project_ids','fleet_asset_list','fleet_ref_asset_list'].includes(index)) {
                account_list.push(index);
            } else if (index === 'account_totals') {
                account_totals = value;
                Object.values(account_totals).forEach(acc => {
                    totalDebitSum += acc.total_debit || 0;
                    acc.total_debit_display = this.formatNumberWithSeparators(acc.total_debit || 0);
                    totalCreditSum += acc.total_credit || 0;
                    acc.total_credit_display = this.formatNumberWithSeparators(acc.total_credit || 0);
                    acc.balance_display = this.formatNumberWithSeparators(acc.total_debit - acc.total_credit);
                });
            }
        }
        this.state.account = account_list;
        this.state.account_data = filtered_data;
        this.state.account_total = account_totals;
        this.state.total_debit = totalDebitSum.toFixed(2);
        this.state.total_debit_display = this.formatNumberWithSeparators(this.state.total_debit);
        this.state.total_credit = totalCreditSum.toFixed(2);
        this.state.total_credit_display = this.formatNumberWithSeparators(this.state.total_credit);
        if (this.unfoldButton.el && this.unfoldButton.el.classList.contains("selected-filter")) {
            this.unfoldButton.el.classList.remove("selected-filter");
        }
    }

    async applyFilter(val, ev, is_delete = false) {
        let account_list = [], account_totals = '';
        let totalDebitSum = 0, totalCreditSum = 0;
        this.state.account = null;
        this.state.account_data = null;
        this.state.account_total = null;
        this.state.filter_applied = true;

        if (!ev) {
            const dv = val.target.attributes["data-value"] ? val.target.attributes["data-value"].value : null;
            if (val.target.name === 'start_date') {
                this.state.date_range = { ...this.state.date_range, start_date: val.target.value };
            } else if (val.target.name === 'end_date') {
                this.state.date_range = { ...this.state.date_range, end_date: val.target.value };
            } else if (['month','year','quarter','last-month','last-year','last-quarter'].includes(dv)) {
                this.state.date_range = dv;
            } else if (dv === 'journal') {
                const id = parseInt(val.target.attributes["data-id"].value, 10);
                if (!val.target.classList.contains("selected-filter")) {
                    this.state.selected_journal_list.push(id);
                    val.target.classList.add("selected-filter");
                } else {
                    this.state.selected_journal_list = this.state.selected_journal_list.filter(i => i !== id);
                    val.target.classList.remove("selected-filter");
                }
            } else if (dv === 'analytic') {
                const id = parseInt(val.target.attributes["data-id"].value, 10);
                if (!val.target.classList.contains("selected-filter")) {
                    this.state.selected_analytic_list.push(id);
                    val.target.classList.add("selected-filter");
                } else {
                    this.state.selected_analytic_list = this.state.selected_analytic_list.filter(i => i !== id);
                    val.target.classList.remove("selected-filter");
                }
            } else if (dv === 'draft') {
                if (val.target.classList.contains("selected-filter")) {
                    const { draft, ...rest } = this.state.options || {};
                    this.state.options = rest;
                    val.target.classList.remove("selected-filter");
                } else {
                    this.state.options = { ...(this.state.options || {}), 'draft': true };
                    val.target.classList.add("selected-filter");
                }
            } else if (dv === 'cash-basis') {
                if (val.target.classList.contains("selected-filter")) {
                    const { cash, ...rest } = this.state.method;
                    this.state.method = { ...rest, 'accrual': true };
                    val.target.classList.remove("selected-filter");
                } else {
                    const { accrual, ...rest } = this.state.method;
                    this.state.method = { ...rest, 'cash': true };
                    val.target.classList.add("selected-filter");
                }
            }
        }

        let filtered_data = await this.orm.call(
            "account.general.ledger", "get_filter_values",
            [this.state.selected_journal_list, this.state.date_range,
             this.state.options, this.state.selected_analytic_list,
             this.state.method, this.state.fleet_filters]);

        for (let index in filtered_data) {
            const value = filtered_data[index];
            if (!['account_totals','journal_ids','analytic_ids',
                  'project_ids','fleet_asset_list','fleet_ref_asset_list'].includes(index)) {
                account_list.push(index);
            } else if (index === 'account_totals') {
                account_totals = value;
                Object.values(account_totals).forEach(acc => {
                    totalDebitSum += acc.total_debit || 0;
                    acc.total_debit_display = this.formatNumberWithSeparators(acc.total_debit || 0);
                    totalCreditSum += acc.total_credit || 0;
                    acc.total_credit_display = this.formatNumberWithSeparators(acc.total_credit || 0);
                    acc.balance_display = this.formatNumberWithSeparators(acc.total_debit - acc.total_credit);
                });
            }
        }
        this.state.account = account_list;
        this.state.account_data = filtered_data;
        this.state.account_total = account_totals;
        this.state.total_debit = totalDebitSum.toFixed(2);
        this.state.total_credit = totalCreditSum.toFixed(2);
        if (this.unfoldButton.el && this.unfoldButton.el.classList.contains("selected-filter")) {
            this.unfoldButton.el.classList.remove("selected-filter");
        }
    }

    async unfoldAll(ev) {
        if (!ev.target.classList.contains("selected-filter")) {
            for (let i = 0; i < this.tbody.el.children.length; i++)
                this.tbody.el.children[i].classList.add('show');
            ev.target.classList.add("selected-filter");
        } else {
            for (let i = 0; i < this.tbody.el.children.length; i++)
                this.tbody.el.children[i].classList.remove('show');
            ev.target.classList.remove("selected-filter");
        }
    }

    filter() {
        var self = this;
        let startDate, endDate, startYear, startMonth, startDay, endYear, endMonth, endDay;
        if (self.state.date_range) {
            const today = new Date();
            if (self.state.date_range === 'year') { startDate = new Date(today.getFullYear(),0,1); endDate = new Date(today.getFullYear(),11,31); }
            else if (self.state.date_range === 'quarter') { const q=Math.floor(today.getMonth()/3); startDate=new Date(today.getFullYear(),q*3,1); endDate=new Date(today.getFullYear(),(q+1)*3,0); }
            else if (self.state.date_range === 'month') { startDate=new Date(today.getFullYear(),today.getMonth(),1); endDate=new Date(today.getFullYear(),today.getMonth()+1,0); }
            else if (self.state.date_range === 'last-month') { startDate=new Date(today.getFullYear(),today.getMonth()-1,1); endDate=new Date(today.getFullYear(),today.getMonth(),0); }
            else if (self.state.date_range === 'last-year') { startDate=new Date(today.getFullYear()-1,0,1); endDate=new Date(today.getFullYear()-1,11,31); }
            else if (self.state.date_range === 'last-quarter') { const lq=Math.floor((today.getMonth()-3)/3); startDate=new Date(today.getFullYear(),lq*3,1); endDate=new Date(today.getFullYear(),(lq+1)*3,0); }
            else { startDate=new Date(self.state.date_range.start_date); endDate=new Date(self.state.date_range.end_date); }
            if (startDate) { startYear=startDate.getFullYear(); startMonth=startDate.getMonth()+1; startDay=startDate.getDate(); }
            if (endDate) { endYear=endDate.getFullYear(); endMonth=endDate.getMonth()+1; endDay=endDate.getDate(); }
        }
        const selectedJournalNames = self.state.selected_journal_list.map(id => {
            const j = (self.state.journals||[]).find(j => j.id===id); return j?j.name:'';
        });
        const selectedAnalyticNames = self.state.selected_analytic_list.map(id => {
            const a = (self.state.analytics||[]).find(a => a.id===id); return a?a.name:'';
        });
        let filters = {
            'journal': selectedJournalNames, 'analytic': selectedAnalyticNames,
            'options': self.state.options, 'start_date': null, 'end_date': null,
            'fleet_asset': self.state.fleet_filters.fleet_asset || null,
            'fleet_ref_asset': self.state.fleet_filters.fleet_ref_asset || null,
            'fleet_project': self.state.fleet_filters.fleet_project_name || null,
            'fleet_ref_project': self.state.fleet_filters.fleet_ref_project_name || null,
        };
        if (startYear && endYear) {
            filters['start_date'] = `${startYear}-${String(startMonth).padStart(2,'0')}-${String(startDay).padStart(2,'0')}`;
            filters['end_date'] = `${endYear}-${String(endMonth).padStart(2,'0')}-${String(endDay).padStart(2,'0')}`;
        }
        return filters;
    }
}
GeneralLedger.defaultProps = { resIds: [] };
GeneralLedger.template = 'gl_template_new';
actionRegistry.add("gen_l", GeneralLedger);