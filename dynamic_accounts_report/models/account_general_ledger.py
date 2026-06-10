# -*- coding: utf-8 -*-
import io
import json
import calendar
from dateutil.relativedelta import relativedelta
import xlsxwriter
from odoo import api, fields, models
from datetime import datetime
from odoo.tools import date_utils


class AccountGeneralLedger(models.TransientModel):
    """General Ledger report with fleet dimension filters"""
    _name = 'account.general.ledger'
    _description = 'General Ledger Report'

    @api.model
    def view_report(self, option, tag):
        """Initial load — all posted entries."""
        account_dict = {}
        account_totals = {}
        move_line_ids = self.env['account.move.line'].search(
            [('parent_state', '=', 'posted')])
        account_ids = move_line_ids.mapped('account_id')
        account_dict['journal_ids'] = self.env[
            'account.journal'].search_read([], ['name'])
        account_dict['analytic_ids'] = self.env[
            'account.analytic.account'].search_read([], ['name'])
        account_dict['project_ids'] = self.env[
            'project.project'].search_read([], ['name'])
        # Distinct license plates for Asset / Ref Asset dropdowns
        account_dict['fleet_asset_list'] = self._get_fleet_asset_list()
        account_dict['fleet_ref_asset_list'] = self._get_fleet_ref_asset_list()

        for account in account_ids:
            move_line_id = move_line_ids.filtered(
                lambda x: x.account_id == account)
            move_line_list = [move_line.read(
                ['date', 'name', 'move_name', 'debit', 'credit',
                 'partner_id', 'account_id', 'journal_id', 'move_id',
                 'analytic_line_ids',
                 'fleet_asset', 'fleet_ref_asset',
                 'fleet_project_id', 'fleet_ref_project_id'])
                for move_line in move_line_id]
            account_dict[account.display_name] = move_line_list
            currency_id = self.env.company.currency_id.symbol
            account_totals[account.display_name] = {
                'total_debit': round(sum(move_line_id.mapped('debit')), 2),
                'total_credit': round(sum(move_line_id.mapped('credit')), 2),
                'currency_id': currency_id,
                'account_id': account.id}
            account_dict['account_totals'] = account_totals
        return account_dict

    @api.model
    def _get_fleet_asset_list(self):
        """Distinct fleet_asset (license plate) values — for Asset dropdown."""
        self.env.cr.execute("""
            SELECT DISTINCT fleet_asset
            FROM account_move_line
            WHERE fleet_asset IS NOT NULL AND fleet_asset != ''
            ORDER BY fleet_asset
        """)
        return [r[0] for r in self.env.cr.fetchall()]

    @api.model
    def _get_fleet_ref_asset_list(self):
        """Distinct fleet_ref_asset values — for Ref Asset dropdown."""
        self.env.cr.execute("""
            SELECT DISTINCT fleet_ref_asset
            FROM account_move_line
            WHERE fleet_ref_asset IS NOT NULL AND fleet_ref_asset != ''
            ORDER BY fleet_ref_asset
        """)
        return [r[0] for r in self.env.cr.fetchall()]

    @api.model
    def get_filter_values(self, journal_id, date_range, options, analytic,
                          method, fleet_filters=None):
        """
        Filtered data for the GL report.
        fleet_filters keys (all optional):
          fleet_project_id, fleet_ref_project_id — integer IDs
          fleet_asset, fleet_ref_asset            — exact license plate string
        """
        account_dict = {}
        account_totals = {}
        today = fields.Date.today()
        quarter_start, quarter_end = date_utils.get_quarter(today)
        prev_q_start = quarter_start - relativedelta(months=3)
        prev_q_end = quarter_start - relativedelta(days=1)

        if not options:
            option_domain = ['posted']
        elif 'draft' in options:
            option_domain = ['posted', 'draft']
        else:
            option_domain = ['posted']

        domain = ([('journal_id', 'in', journal_id),
                   ('parent_state', 'in', option_domain)]
                  if journal_id
                  else [('parent_state', 'in', option_domain)])

        if method and 'cash' in method:
            domain += [('journal_id', 'in',
                        self.env.company.tax_cash_basis_journal_id.ids)]
        if analytic:
            al = self.env['account.analytic.line'].search(
                [('account_id', 'in', analytic)]).mapped('id')
            domain += [('analytic_line_ids', 'in', al)]

        if date_range:
            if date_range == 'month':
                domain += [('date', '>=', today.replace(day=1)),
                           ('date', '<=', today)]
            elif date_range == 'year':
                domain += [('date', '>=', today.replace(month=1, day=1)),
                           ('date', '<=', today)]
            elif date_range == 'quarter':
                domain += [('date', '>=', quarter_start),
                           ('date', '<=', quarter_end)]
            elif date_range == 'last-month':
                lms = today.replace(day=1) - relativedelta(months=1)
                lme = lms + relativedelta(
                    day=calendar.monthrange(lms.year, lms.month)[1])
                domain += [('date', '>=', lms), ('date', '<=', lme)]
            elif date_range == 'last-year':
                lys = today.replace(month=1, day=1) - relativedelta(years=1)
                lye = lys.replace(month=12, day=31)
                domain += [('date', '>=', lys), ('date', '<=', lye)]
            elif date_range == 'last-quarter':
                domain += [('date', '>=', prev_q_start),
                           ('date', '<=', prev_q_end)]
            elif isinstance(date_range, dict):
                if 'start_date' in date_range and 'end_date' in date_range:
                    domain += [('date', '>=',
                                datetime.strptime(date_range['start_date'],
                                                  '%Y-%m-%d').date()),
                               ('date', '<=',
                                datetime.strptime(date_range['end_date'],
                                                  '%Y-%m-%d').date())]
                elif 'start_date' in date_range:
                    domain += [('date', '>=',
                                datetime.strptime(date_range['start_date'],
                                                  '%Y-%m-%d').date())]
                elif 'end_date' in date_range:
                    domain += [('date', '<=',
                                datetime.strptime(date_range['end_date'],
                                                  '%Y-%m-%d').date())]

        # Fleet filters
        if fleet_filters:
            if fleet_filters.get('fleet_project_id'):
                domain += [('fleet_project_id', '=',
                             int(fleet_filters['fleet_project_id']))]
            if fleet_filters.get('fleet_ref_project_id'):
                domain += [('fleet_ref_project_id', '=',
                             int(fleet_filters['fleet_ref_project_id']))]
            if fleet_filters.get('fleet_asset'):
                domain += [('fleet_asset', '=', fleet_filters['fleet_asset'])]
            if fleet_filters.get('fleet_ref_asset'):
                domain += [('fleet_ref_asset', '=',
                             fleet_filters['fleet_ref_asset'])]

        move_line_ids = self.env['account.move.line'].search(domain)
        account_ids = move_line_ids.mapped('account_id')
        account_dict['journal_ids'] = self.env[
            'account.journal'].search_read([], ['name'])
        account_dict['analytic_ids'] = self.env[
            'account.analytic.account'].search_read([], ['name'])
        account_dict['project_ids'] = self.env[
            'project.project'].search_read([], ['name'])
        account_dict['fleet_asset_list'] = self._get_fleet_asset_list()
        account_dict['fleet_ref_asset_list'] = self._get_fleet_ref_asset_list()

        for account in account_ids:
            move_line_id = move_line_ids.filtered(
                lambda x: x.account_id == account)
            move_line_list = [move_line.read(
                ['date', 'name', 'move_name', 'debit', 'credit',
                 'partner_id', 'account_id', 'journal_id', 'move_id',
                 'analytic_line_ids',
                 'fleet_asset', 'fleet_ref_asset',
                 'fleet_project_id', 'fleet_ref_project_id'])
                for move_line in move_line_id]
            account_dict[account.display_name] = move_line_list
            currency_id = self.env.company.currency_id.symbol
            total_debit = round(sum(move_line_id.mapped('debit')), 2)
            total_credit = round(sum(move_line_id.mapped('credit')), 2)
            account_totals[account.display_name] = {
                'total_debit': total_debit,
                'total_debit_display': "{:,.2f}".format(total_debit),
                'total_credit': total_credit,
                'total_credit_display': "{:,.2f}".format(total_credit),
                'currency_id': currency_id,
                'account_id': account.id}
            account_dict['account_totals'] = account_totals
        return account_dict

    @api.model
    def get_xlsx_report(self, data, response, report_name, report_action):
        data = json.loads(data)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        start_date = data['filters'].get('start_date') or ''
        end_date = data['filters'].get('end_date') or ''
        sheet = workbook.add_worksheet()
        head = workbook.add_format({'align': 'center', 'bold': True, 'font_size': '15px'})
        sub_heading = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px',
             'border': 1, 'bg_color': '#D3D3D3', 'border_color': 'black'})
        filter_head = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px',
             'border': 1, 'bg_color': '#D3D3D3', 'border_color': 'black'})
        filter_body = workbook.add_format(
            {'align': 'center', 'bold': True, 'font_size': '10px'})
        txt_name = workbook.add_format({'font_size': '10px', 'border': 1})
        txt_name.set_indent(2)
        for i, w in enumerate([30,20,15,15,18,18,18,18]):
            sheet.set_column(i, i, w)
        col = 0
        sheet.write('A1:b1', report_name, head)
        sheet.write('B3', 'Date Range', filter_head)
        sheet.write('B4', 'Journals', filter_head)
        sheet.write('B5', 'Analytic', filter_head)
        sheet.write('B6', 'Options', filter_head)
        sheet.write('B7', 'Asset', filter_head)
        sheet.write('B8', 'Ref Asset', filter_head)
        sheet.write('B9', 'Project', filter_head)
        sheet.write('B10', 'Ref Project', filter_head)
        if start_date or end_date:
            sheet.merge_range('C3:G3', f"{start_date} to {end_date}", filter_body)
        if data['filters'].get('journal'):
            sheet.merge_range('C4:G4', ', '.join(data['filters']['journal']), filter_body)
        if data['filters'].get('analytic'):
            sheet.merge_range('C5:G5', ', '.join(data['filters']['analytic']), filter_body)
        if data['filters'].get('options'):
            sheet.merge_range('C6:G6', ', '.join(data['filters']['options'].keys()), filter_body)
        if data['filters'].get('fleet_asset'):
            sheet.merge_range('C7:G7', data['filters']['fleet_asset'], filter_body)
        if data['filters'].get('fleet_ref_asset'):
            sheet.merge_range('C8:G8', data['filters']['fleet_ref_asset'], filter_body)
        if data['filters'].get('fleet_project'):
            sheet.merge_range('C9:G9', data['filters']['fleet_project'], filter_body)
        if data['filters'].get('fleet_ref_project'):
            sheet.merge_range('C10:G10', data['filters']['fleet_ref_project'], filter_body)
        if data and report_action == 'dynamic_accounts_report.action_general_ledger':
            row = 11
            sheet.write(row, col, ' ', sub_heading)
            sheet.write(row, col + 1, 'Date', sub_heading)
            sheet.merge_range(row, col+2, row, col+4, 'Communication', sub_heading)
            sheet.merge_range(row, col+5, row, col+6, 'Partner', sub_heading)
            sheet.write(row, col+7, 'Asset', sub_heading)
            sheet.write(row, col+8, 'Ref Asset', sub_heading)
            sheet.write(row, col+9, 'Project', sub_heading)
            sheet.write(row, col+10, 'Ref Project', sub_heading)
            sheet.merge_range(row, col+11, row, col+12, 'Debit', sub_heading)
            sheet.merge_range(row, col+13, row, col+14, 'Credit', sub_heading)
            sheet.merge_range(row, col+15, row, col+16, 'Balance', sub_heading)
            if data.get('account'):
                for account in data['account']:
                    row += 1
                    sheet.write(row, col, account, txt_name)
                    for c in range(1, 17):
                        try:
                            sheet.write(row, col+c, ' ', txt_name)
                        except Exception:
                            pass
                    for rec in data['data'][account]:
                        row += 1
                        partner = rec[0].get('partner_id')
                        proj = rec[0].get('fleet_project_id')
                        ref_proj = rec[0].get('fleet_ref_project_id')
                        sheet.write(row, col, rec[0].get('move_name', ''), txt_name)
                        sheet.write(row, col+1, str(rec[0].get('date', '')), txt_name)
                        sheet.merge_range(row, col+2, row, col+4, rec[0].get('name', ''), txt_name)
                        sheet.merge_range(row, col+5, row, col+6, partner[1] if partner else '', txt_name)
                        sheet.write(row, col+7, rec[0].get('fleet_asset') or '', txt_name)
                        sheet.write(row, col+8, rec[0].get('fleet_ref_asset') or '', txt_name)
                        sheet.write(row, col+9, proj[1] if proj else '', txt_name)
                        sheet.write(row, col+10, ref_proj[1] if ref_proj else '', txt_name)
                        sheet.merge_range(row, col+11, row, col+12, rec[0].get('debit', 0), txt_name)
                        sheet.merge_range(row, col+13, row, col+14, rec[0].get('credit', 0), txt_name)
                        sheet.merge_range(row, col+15, row, col+16, ' ', txt_name)
                row += 1
                sheet.merge_range(row, col, row, col+10, 'Total', filter_head)
                sheet.merge_range(row, col+11, row, col+12,
                                  data['grand_total']['total_debit_display'], filter_head)
                sheet.merge_range(row, col+13, row, col+14,
                                  data['grand_total']['total_credit_display'], filter_head)
                sheet.merge_range(row, col+15, row, col+16,
                                  float(data['grand_total']['total_debit']) -
                                  float(data['grand_total']['total_credit']), filter_head)
        workbook.close()
        output.seek(0)
        response.stream.write(output.read())
        output.close()