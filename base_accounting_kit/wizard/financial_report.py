# -*- coding: utf-8 -*-
#############################################################################
#
#    Cybrosys Technologies Pvt. Ltd.
#
#    Copyright (C) 2024-TODAY Cybrosys Technologies(<https://www.cybrosys.com>)
#    Author: Cybrosys Techno Solutions(<https://www.cybrosys.com>)
#
#    You can modify it under the terms of the GNU LESSER
#    GENERAL PUBLIC LICENSE (LGPL v3), Version 3.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU LESSER GENERAL PUBLIC LICENSE (LGPL v3) for more details.
#
#    You should have received a copy of the GNU LESSER GENERAL PUBLIC LICENSE
#    (LGPL v3) along with this program.
#    If not, see <http://www.gnu.org/licenses/>.
#
#############################################################################
import re
from odoo import api, models, fields


class FinancialReport(models.TransientModel):
    _name = "financial.report"
    _inherit = "account.report"
    _description = "Financial Reports"

    section_main_report_ids = fields.Many2many(
        string="Section Of", comodel_name='account.report',
        relation="account_financial_report_section_rel",
        column1="sub_report_id", column2="main_report_id",
    )
    section_report_ids = fields.Many2many(
        string="Sections", comodel_name='account.report',
        relation="account_financial_report_section_rel",
        column1="main_report_id", column2="sub_report_id",
    )
    name = fields.Char(
        string="Financial Report", default="Financial Report",
        required=True, translate=True,
    )
    target_move = fields.Selection([
        ('posted', 'All Posted Entries'),
        ('all', 'All Entries'),
    ], string='Target Moves', required=True, default='posted')
    view_format = fields.Selection([
        ('vertical', 'Vertical'),
        ('horizontal', 'Horizontal'),
    ], default='vertical', string="Format")

    enable_filter = fields.Boolean(string='Enable Comparison', default=False)
    account_report_id = fields.Many2one(
        'account.financial.report', string='Account Reports', required=True,
    )
    date_from = fields.Date(string='Start Date')
    date_to = fields.Date(string='End Date')
    debit_credit = fields.Boolean(
        string='Display Debit/Credit Columns', default=True,
    )
    company_id = fields.Many2one(
        'res.company', string='Company', index=True,
        default=lambda self: self.env.company.id,
    )

    # ── NEW: Fleet filter fields ──────────────────────────────────────────────
    fleet_project_id = fields.Many2one(
        'project.project',
        string='Project',
        help='Filter journal lines by Project (fleet_project_id).\n'
             'Leave blank to include all.',
    )
    fleet_ref_project_id = fields.Many2one(
        'project.project',
        string='Ref Project',
        help='Filter journal lines by Ref Project (fleet_ref_project_id).\n'
             'Leave blank to include all.',
    )
    fleet_asset = fields.Char(
        string='Asset (License Plate)',
        help='Filter journal lines by vehicle license plate (fleet_asset).\n'
             'e.g. TN59CM205. Leave blank to include all.',
    )
    fleet_ref_asset = fields.Char(
        string='Ref Asset (License Plate)',
        help='Filter journal lines by ref vehicle license plate (fleet_ref_asset).',
    )

    # ─────────────────────────────────────────────
    # _build_contexts — passes fleet filters into used_context
    # ─────────────────────────────────────────────

    def _build_contexts(self, data):
        result = {}
        result['journal_ids'] = (
            'journal_ids' in data['form']
            and data['form']['journal_ids'] or False
        )
        result['state'] = (
            'target_move' in data['form']
            and data['form']['target_move'] or ''
        )
        result['date_from'] = data['form']['date_from'] or False
        result['date_to'] = data['form']['date_to'] or False
        result['strict_range'] = True if result['date_from'] else False

        # Pass fleet filters into context so _compute_account_balance
        # and find_journal_items can apply them
        fp = data['form'].get('fleet_project_id')
        frp = data['form'].get('fleet_ref_project_id')
        if fp:
            result['fleet_project_id'] = fp[0] if isinstance(fp, (list, tuple)) else fp
        if frp:
            result['fleet_ref_project_id'] = frp[0] if isinstance(frp, (list, tuple)) else frp
        if data['form'].get('fleet_asset'):
            result['fleet_asset'] = data['form']['fleet_asset'].strip()
        if data['form'].get('fleet_ref_asset'):
            result['fleet_ref_asset'] = data['form']['fleet_ref_asset'].strip()

        return result

    @api.model
    def _get_account_report(self):
        reports = []
        if self._context.get('active_id'):
            menu = self.env['ir.ui.menu'].browse(
                self._context.get('active_id')
            ).name
            reports = self.env['account.financial.report'].search(
                [('name', 'ilike', menu)]
            )
        return reports and reports[0] or False

    def view_report_pdf(self):
        self.ensure_one()
        data = dict()
        data['ids'] = self.env.context.get('active_ids', [])
        data['model'] = self.env.context.get('active_model', 'ir.ui.menu')
        data['form'] = self.read([
            'date_from', 'enable_filter', 'debit_credit', 'date_to',
            'account_report_id', 'target_move', 'view_format', 'company_id',
            # NEW fleet filter fields
            'fleet_project_id', 'fleet_ref_project_id',
            'fleet_asset', 'fleet_ref_asset',
        ])[0]
        used_context = self._build_contexts(data)
        data['form']['used_context'] = dict(
            used_context,
            lang=self.env.context.get('lang') or 'en_US',
        )

        report_lines = self.get_account_lines(data['form'])
        journal_items = self.find_journal_items(report_lines, data['form'])

        def set_report_level(rec):
            level = 1
            if not rec['parent']:
                return level
            else:
                for line in report_lines:
                    key = 'a_id' if line['type'] == 'account' else 'id'
                    if line[key] == rec['parent']:
                        return level + set_report_level(line)

        for item in report_lines:
            item['balance'] = round(item['balance'], 2)
            if not item['parent']:
                item['level'] = 1
                parent = item
                report_name = item['name']
                id = item['id']
                report_id = item['r_id']
            else:
                item['level'] = set_report_level(item)

        currency = self._get_currency()
        data['currency'] = currency
        data['journal_items'] = journal_items
        data['report_lines'] = report_lines
        return self.env.ref(
            'base_accounting_kit.financial_report_pdf'
        ).report_action(self, data)

    def _compute_account_balance(self, accounts):
        """
        Compute balance/debit/credit for accounts.
        Fleet filters from context are applied via _query_get().
        """
        mapping = {
            'balance': "COALESCE(SUM(debit),0) - COALESCE(SUM(credit), 0) as balance",
            'debit': "COALESCE(SUM(debit), 0) as debit",
            'credit': "COALESCE(SUM(credit), 0) as credit",
        }
        res = {}
        for account in accounts:
            res[account.id] = dict((fn, 0.0) for fn in mapping.keys())

        if accounts:
            tables, where_clause, where_params = (
                self.env['account.move.line']._query_get()
            )
            tables = tables.replace('"', '') if tables else "account_move_line"
            wheres = [""]
            if where_clause.strip():
                wheres.append(where_clause.strip())

            # Apply fleet filters to the balance query
            fleet_filters, fleet_params = self._get_fleet_sql_filters()
            if fleet_filters:
                wheres.append(fleet_filters.lstrip(' AND '))

            filters = " AND ".join(wheres)
            request = (
                "SELECT account_id as id, "
                + ', '.join(mapping.values())
                + " FROM " + tables
                + " WHERE account_id IN %s "
                + filters
                + " GROUP BY account_id"
            )
            params = (tuple(accounts._ids),) + tuple(where_params) + tuple(fleet_params)
            self.env.cr.execute(request, params)
            for row in self.env.cr.dictfetchall():
                res[row['id']] = row
        return res

    def _get_fleet_sql_filters(self):
        """
        Build SQL WHERE fragment + params for fleet filters from context.
        Returns (sql_fragment_string, params_tuple).
        The fragment starts with ' AND ' so it can be appended directly.
        """
        ctx = self.env.context
        sql = ''
        params = []
        if ctx.get('fleet_project_id'):
            sql += ' AND fleet_project_id = %s'
            params.append(ctx['fleet_project_id'])
        if ctx.get('fleet_ref_project_id'):
            sql += ' AND fleet_ref_project_id = %s'
            params.append(ctx['fleet_ref_project_id'])
        if ctx.get('fleet_asset'):
            sql += ' AND fleet_asset ILIKE %s'
            params.append(f"%{ctx['fleet_asset']}%")
        if ctx.get('fleet_ref_asset'):
            sql += ' AND fleet_ref_asset ILIKE %s'
            params.append(f"%{ctx['fleet_ref_asset']}%")
        return sql, tuple(params)

    def _compute_report_balance(self, reports):
        res = {}
        fields_list = ['credit', 'debit', 'balance']
        for report in reports:
            if report.id in res:
                continue
            res[report.id] = dict((fn, 0.0) for fn in fields_list)
            if report.type == 'accounts':
                res[report.id]['account'] = self._compute_account_balance(
                    report.account_ids
                )
                for value in res[report.id]['account'].values():
                    for field in fields_list:
                        res[report.id][field] += value.get(field)
            elif report.type == 'account_type':
                accounts = self.env['account.account'].search(
                    [('account_type', '=', report.account_type_ids)]
                )
                if report.name == "Expenses":
                    accounts = self.env['account.account'].search([
                        ('account_type', 'in', [
                            "expense", "expense_depreciation",
                            "expense_direct_cost"
                        ])
                    ])
                if report.name == "Liability":
                    accounts = self.env['account.account'].search([
                        ('account_type', 'in', [
                            "liability_payable", "equity",
                            "liability_current", "liability_non_current"
                        ])
                    ])
                if report.name == "Assets":
                    accounts = self.env['account.account'].search([
                        ('account_type', 'in', [
                            "asset_receivable", "asset_cash", "asset_current",
                            "asset_non_current", "asset_prepayments",
                            "asset_fixed"
                        ])
                    ])
                res[report.id]['account'] = self._compute_account_balance(accounts)
                for value in res[report.id]['account'].values():
                    for field in fields_list:
                        res[report.id][field] += value.get(field)
            elif report.type == 'account_report' and report.account_report_id:
                res2 = self._compute_report_balance(report.account_report_id)
                for key, value in res2.items():
                    for field in fields_list:
                        res[report.id][field] += value[field]
            elif report.type == 'sum':
                res2 = self._compute_report_balance(report.children_ids)
                for key, value in res2.items():
                    for field in fields_list:
                        res[report.id][field] += value[field]
        return res

    def get_account_lines(self, data):
        lines = []
        account_report = self.env['account.financial.report'].search(
            [('id', '=', data['account_report_id'][0])]
        )
        child_reports = account_report._get_children_by_order()
        res = self.with_context(
            data.get('used_context')
        )._compute_report_balance(child_reports)

        if data['enable_filter']:
            comparison_res = self._compute_report_balance(child_reports)
            for report_id, value in comparison_res.items():
                res[report_id]['comp_bal'] = value['balance']
                report_acc = res[report_id].get('account')
                if report_acc:
                    for account_id, val in (
                        comparison_res[report_id].get('account').items()
                    ):
                        report_acc[account_id]['comp_bal'] = val['balance']

        for report in child_reports:
            r_name = str(report.name)
            r_name = re.sub('[^0-9a-zA-Z]+', '', r_name)
            if report.parent_id:
                p_name = str(report.parent_id.name)
                p_name = re.sub('[^0-9a-zA-Z]+', '', p_name) + str(report.parent_id.id)
            else:
                p_name = False
            vals = {
                'r_id': report.id,
                'id': r_name + str(report.id),
                'sequence': report.sequence,
                'parent': p_name,
                'name': report.name,
                'balance': res[report.id]['balance'] * int(report.sign),
                'type': 'report',
                'level': (
                    bool(report.style_overwrite)
                    and report.style_overwrite
                    or report.level
                ),
                'account_type': report.type or False,
            }
            if data['debit_credit']:
                vals['debit'] = res[report.id]['debit']
                vals['credit'] = res[report.id]['credit']
            if data['enable_filter']:
                vals['balance_cmp'] = res[report.id]['comp_bal'] * int(report.sign)
            lines.append(vals)

            if report.display_detail == 'no_detail':
                continue

            if res[report.id].get('account'):
                sub_lines = []
                for account_id, value in res[report.id]['account'].items():
                    flag = False
                    account = self.env['account.account'].browse(account_id)
                    vals = {
                        'account': account.id,
                        'a_id': account.code + re.sub(
                            '[^0-9a-zA-Z]+', 'acnt', account.name
                        ) + str(account.id),
                        'name': account.code + '-' + account.name,
                        'balance': value['balance'] * int(report.sign) or 0.0,
                        'type': 'account',
                        'parent': r_name + str(report.id),
                        'level': (
                            report.display_detail == 'detail_with_hierarchy' and 4
                        ),
                        'account_type': account.account_type,
                    }
                    if data['debit_credit']:
                        vals['debit'] = value['debit']
                        vals['credit'] = value['credit']
                        for company in account.company_ids:
                            if not company.currency_id.is_zero(vals['debit']) \
                                    or not company.currency_id.is_zero(vals['credit']):
                                flag = True
                    for company in account.company_ids:
                        if not company.currency_id.is_zero(vals['balance']):
                            flag = True
                    if data['enable_filter']:
                        vals['balance_cmp'] = value['comp_bal'] * int(report.sign)
                        for company in account.company_ids:
                            if not company.currency_id.is_zero(vals['balance_cmp']):
                                flag = True
                    if flag:
                        sub_lines.append(vals)
                lines += sorted(sub_lines, key=lambda sub_line: sub_line['name'])
        return lines

    def find_journal_items(self, report_lines, form):
        """
        Find journal items for each account line.
        Fleet filters applied when set in form data.
        """
        cr = self.env.cr
        journal_items = []

        # Build fleet filter SQL fragment
        fleet_sql = ''
        fleet_vals_extra = []
        fp = form.get('fleet_project_id')
        frp = form.get('fleet_ref_project_id')
        fleet_asset = (form.get('fleet_asset') or '').strip()
        fleet_ref_asset = (form.get('fleet_ref_asset') or '').strip()

        if fp:
            pid = fp[0] if isinstance(fp, (list, tuple)) else fp
            fleet_sql += ' AND aml.fleet_project_id = %s'
            fleet_vals_extra.append(pid)
        if frp:
            pid = frp[0] if isinstance(frp, (list, tuple)) else frp
            fleet_sql += ' AND aml.fleet_ref_project_id = %s'
            fleet_vals_extra.append(pid)
        if fleet_asset:
            fleet_sql += ' AND aml.fleet_asset ILIKE %s'
            fleet_vals_extra.append(f'%{fleet_asset}%')
        if fleet_ref_asset:
            fleet_sql += ' AND aml.fleet_ref_asset ILIKE %s'
            fleet_vals_extra.append(f'%{fleet_ref_asset}%')

        for i in report_lines:
            if i['type'] == 'account':
                account = i['account']
                if form['target_move'] == 'posted':
                    search_query = (
                        "SELECT aml.id, am.id as j_id, aml.account_id, "
                        "aml.date, aml.name as label, am.name, "
                        "(aml.debit-aml.credit) as balance, "
                        "aml.debit, aml.credit, aml.partner_id "
                        "FROM account_move_line aml "
                        "JOIN account_move am ON (aml.move_id=am.id AND am.state=%s) "
                        "WHERE aml.account_id=%s"
                    )
                    vals = [form['target_move']]
                else:
                    search_query = (
                        "SELECT aml.id, am.id as j_id, aml.account_id, "
                        "aml.date, aml.name as label, am.name, "
                        "(aml.debit-aml.credit) as balance, "
                        "aml.debit, aml.credit, aml.partner_id "
                        "FROM account_move_line aml "
                        "JOIN account_move am ON (aml.move_id=am.id) "
                        "WHERE aml.account_id=%s"
                    )
                    vals = []

                if form['date_from'] and form['date_to']:
                    search_query += " AND aml.date>=%s AND aml.date<=%s"
                    vals += [account, form['date_from'], form['date_to']]
                elif form['date_from']:
                    search_query += " AND aml.date>=%s"
                    vals += [account, form['date_from']]
                elif form['date_to']:
                    search_query += " AND aml.date<=%s"
                    vals += [account, form['date_to']]
                else:
                    vals += [account]

                # Append fleet filters
                search_query += fleet_sql
                vals += fleet_vals_extra

                cr.execute(search_query, tuple(vals))
                items = cr.dictfetchall()

                for j in items:
                    temp = j['id']
                    j['id'] = re.sub('[^0-9a-zA-Z]+', '', i['name']) + str(temp)
                    j['p_id'] = str(i['a_id'])
                    j['type'] = 'journal_item'
                    journal_items.append(j)
        return journal_items

    @api.model
    def _get_currency(self):
        journal = self.env['account.journal'].browse(
            self.env.context.get('default_journal_id', False)
        )
        if journal.currency_id:
            return journal.currency_id.id
        return self.env.company.currency_id.symbol


class ProfitLossPdf(models.AbstractModel):
    _name = 'report.base_accounting_kit.report_financial'
    _description = 'Financial Report'

    @api.model
    def _get_report_values(self, docids, data=None):
        ctx = {
            'data': data,
            'journal_items': data['journal_items'],
            'report_lines': data['report_lines'],
            'account_report': data['form']['account_report_id'][1],
            'currency': data['currency'],
        }
        return ctx
