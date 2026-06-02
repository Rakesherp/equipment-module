# -*- coding: utf-8 -*-
import time
from odoo import api, models, _
from odoo.exceptions import UserError


class ReportGeneralLedger(models.AbstractModel):
    _name = 'report.base_accounting_kit.report_general_ledger'
    _description = 'General Ledger Report'

    def _get_account_move_entry(self, accounts, init_balance,
                                sortby, display_account):
        """
        Returns accounts with move_lines including fleet columns.

        SQL design:
        - Project names are resolved to plain text in a subquery (fp_name,
          rfp_name) because project_project.name is jsonb in Odoo 18.
        - The outer query groups by l.id (primary key) so all other
          per-line columns are functionally determined — no SUM needed
          for debit/credit per line. Running balance is computed in Python.
        """
        cr = self.env.cr
        MoveLine = self.env['account.move.line']
        move_lines = {x: [] for x in accounts.ids}

        # ── Fleet filters from context ───────────────────────────────────────
        ctx = self.env.context
        fleet_project_id = ctx.get('fleet_project_id')
        fleet_ref_project_id = ctx.get('fleet_ref_project_id')
        fleet_asset = (ctx.get('fleet_asset') or '').strip()
        fleet_ref_asset = (ctx.get('fleet_ref_asset') or '').strip()

        fleet_filters = ''
        fleet_params_extra = []
        if fleet_project_id:
            fleet_filters += ' AND l.fleet_project_id = %s'
            fleet_params_extra.append(fleet_project_id)
        if fleet_ref_project_id:
            fleet_filters += ' AND l.fleet_ref_project_id = %s'
            fleet_params_extra.append(fleet_ref_project_id)
        if fleet_asset:
            fleet_filters += ' AND l.fleet_asset ILIKE %s'
            fleet_params_extra.append(f'%{fleet_asset}%')
        if fleet_ref_asset:
            fleet_filters += ' AND l.fleet_ref_asset ILIKE %s'
            fleet_params_extra.append(f'%{fleet_ref_asset}%')

        # ── Initial balance ──────────────────────────────────────────────────
        if init_balance:
            init_tables, init_where_clause, init_where_params = \
                MoveLine.with_context(
                    date_from=self.env.context.get('date_from'),
                    date_to=False,
                    initial_bal=True,
                )._query_get()
            init_wheres = [""]
            if init_where_clause.strip():
                init_wheres.append(init_where_clause.strip())
            init_filters = " AND ".join(init_wheres)
            filters = init_filters.replace(
                'account_move_line__move_id', 'm'
            ).replace('account_move_line', 'l')

            sql = (
                """SELECT 0 AS lid, l.account_id AS account_id,
                '' AS ldate, '' AS lcode, 0.0 AS amount_currency, '' AS lref,
                'Initial Balance' AS lname,
                COALESCE(SUM(l.debit),0.0) AS debit,
                COALESCE(SUM(l.credit),0.0) AS credit,
                COALESCE(SUM(l.debit),0) - COALESCE(SUM(l.credit),0) AS balance,
                '' AS lpartner_id, '' AS move_name, '' AS mmove_id,
                '' AS currency_code, NULL AS currency_id,
                '' AS invoice_id, '' AS invoice_type,
                '' AS invoice_number, '' AS partner_name,
                '' AS fleet_asset, '' AS fleet_ref_asset,
                '' AS fleet_project_name, '' AS fleet_ref_project_name
                FROM account_move_line l
                LEFT JOIN account_move m ON (l.move_id=m.id)
                LEFT JOIN res_currency c ON (l.currency_id=c.id)
                LEFT JOIN res_partner p ON (l.partner_id=p.id)
                LEFT JOIN account_move i ON (m.id=i.id)
                JOIN account_journal j ON (l.journal_id=j.id)
                WHERE l.account_id IN %s"""
                + filters
                + fleet_filters
                + ' GROUP BY l.account_id'
            )
            params = (
                (tuple(accounts.ids),)
                + tuple(init_where_params)
                + tuple(fleet_params_extra)
            )
            cr.execute(sql, params)
            for row in cr.dictfetchall():
                move_lines[row.pop('account_id')].append(row)

        # ── Sort ─────────────────────────────────────────────────────────────
        sql_sort = 'l.id, l.date, l.move_id'
        if sortby == 'sort_journal_partner':
            sql_sort = 'j.code, p.name, l.id, l.move_id'

        # ── Main move lines ──────────────────────────────────────────────────
        tables, where_clause, where_params = MoveLine._query_get()
        wheres = [""]
        if where_clause.strip():
            wheres.append(where_clause.strip())
        filters = " AND ".join(wheres)
        filters = filters.replace(
            'account_move_line__move_id', 'm'
        ).replace('account_move_line', 'l')

        # KEY FIX:
        # 1. Resolve jsonb project names to text in inner subquery → fp_name, rfp_name
        # 2. GROUP BY l.id (primary key) — functionally determines all line columns
        # 3. No SUM on per-line debit/credit (each group = 1 row since GROUP BY id)
        # 4. Running balance is accumulated in Python loop below
        sql = (
            """SELECT
                l.id AS lid,
                l.account_id AS account_id,
                l.date AS ldate,
                j.code AS lcode,
                l.currency_id,
                l.amount_currency,
                l.ref AS lref,
                l.name AS lname,
                COALESCE(l.debit, 0) AS debit,
                COALESCE(l.credit, 0) AS credit,
                COALESCE(l.debit, 0) - COALESCE(l.credit, 0) AS balance,
                m.name AS move_name,
                c.symbol AS currency_code,
                p.name AS partner_name,
                COALESCE(l.fleet_asset, '') AS fleet_asset,
                COALESCE(l.fleet_ref_asset, '') AS fleet_ref_asset,
                COALESCE(l.fp_name, '') AS fleet_project_name,
                COALESCE(l.rfp_name, '') AS fleet_ref_project_name
            FROM (
                SELECT
                    aml.*,
                    COALESCE(pp.name->>'en_US', '') AS fp_name,
                    COALESCE(rp.name->>'en_US', '') AS rfp_name
                FROM account_move_line aml
                LEFT JOIN project_project pp
                    ON aml.fleet_project_id = pp.id
                LEFT JOIN project_project rp
                    ON aml.fleet_ref_project_id = rp.id
            ) l
            JOIN account_move m ON (l.move_id = m.id)
            LEFT JOIN res_currency c ON (l.currency_id = c.id)
            LEFT JOIN res_partner p ON (l.partner_id = p.id)
            JOIN account_journal j ON (l.journal_id = j.id)
            JOIN account_account acc ON (l.account_id = acc.id)
            WHERE l.account_id IN %s """
            + filters
            + fleet_filters
            + ' ORDER BY ' + sql_sort
        )
        params = (
            (tuple(accounts.ids),)
            + tuple(where_params)
            + tuple(fleet_params_extra)
        )
        cr.execute(sql, params)

        # Accumulate running balance per account in Python
        for row in cr.dictfetchall():
            balance = 0
            for line in move_lines.get(row['account_id']):
                balance += line['debit'] - line['credit']
            row['balance'] += balance
            move_lines[row.pop('account_id')].append(row)

        # ── Build account result ─────────────────────────────────────────────
        account_res = []
        for account in accounts:
            account_company = self.env.company
            currency = account.currency_id or account_company.currency_id
            res = dict((fn, 0.0) for fn in ['credit', 'debit', 'balance'])
            res['code'] = account.code
            res['name'] = account.name
            res['move_lines'] = move_lines[account.id]
            for line in res.get('move_lines'):
                res['debit'] += line['debit']
                res['credit'] += line['credit']
                res['balance'] = line['balance']
            if display_account == 'all':
                account_res.append(res)
            if display_account == 'movement' and res.get('move_lines'):
                account_res.append(res)
            if display_account == 'not_zero' and not currency.is_zero(
                    res['balance']):
                account_res.append(res)
        return account_res

    @api.model
    def _get_report_values(self, docids, data=None):
        if not data.get('form') or not self.env.context.get('active_model'):
            raise UserError(
                _("Form content is missing, this report cannot be printed.")
            )

        model = self.env.context.get('active_model')
        docs = self.env[model].browse(
            self.env.context.get('active_ids', [])
        )

        init_balance = data['form'].get('initial_balance', True)
        sortby = data['form'].get('sortby', 'sort_date')
        display_account = data['form']['display_account']

        codes = []
        if data['form'].get('journal_ids', False):
            codes = [
                j.code for j in self.env['account.journal'].search(
                    [('id', 'in', data['form']['journal_ids'])]
                )
            ]

        # ── Fleet filter display names for report header ──────────────────────
        form = data['form']
        fleet_project_name = ''
        fleet_ref_project_name = ''
        fp_raw = form.get('fleet_project_id')
        frp_raw = form.get('fleet_ref_project_id')

        if fp_raw:
            pid = fp_raw[0] if isinstance(fp_raw, (list, tuple)) else fp_raw
            proj = self.env['project.project'].browse(pid)
            fleet_project_name = proj.name if proj else ''
        if frp_raw:
            pid = frp_raw[0] if isinstance(frp_raw, (list, tuple)) else frp_raw
            proj = self.env['project.project'].browse(pid)
            fleet_ref_project_name = proj.name if proj else ''

        fleet_asset = form.get('fleet_asset') or ''
        fleet_ref_asset = form.get('fleet_ref_asset') or ''

        # ── Pass fleet filters into used_context ─────────────────────────────
        used_ctx = data['form'].get('used_context', {}).copy()
        if fp_raw:
            used_ctx['fleet_project_id'] = (
                fp_raw[0] if isinstance(fp_raw, (list, tuple)) else fp_raw
            )
        if frp_raw:
            used_ctx['fleet_ref_project_id'] = (
                frp_raw[0] if isinstance(frp_raw, (list, tuple)) else frp_raw
            )
        if fleet_asset:
            used_ctx['fleet_asset'] = fleet_asset
        if fleet_ref_asset:
            used_ctx['fleet_ref_asset'] = fleet_ref_asset

        accounts = (
            docs if model == 'account.account'
            else self.env['account.account'].search([])
        )
        accounts_res = self.with_context(used_ctx)._get_account_move_entry(
            accounts, init_balance, sortby, display_account
        )

        return {
            'doc_ids': docids,
            'doc_model': model,
            'data': data['form'],
            'docs': docs,
            'time': time,
            'Accounts': accounts_res,
            'print_journal': codes,
            'fleet_project_name': fleet_project_name,
            'fleet_ref_project_name': fleet_ref_project_name,
            'fleet_asset': fleet_asset,
            'fleet_ref_asset': fleet_ref_asset,
        }