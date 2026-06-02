# -*- coding: utf-8 -*-
from odoo import fields, models, _
from odoo.exceptions import UserError


class AccountReportGeneralLedger(models.TransientModel):
    _name = "account.report.general.ledger"
    _inherit = "account.common.account.report"
    _description = "General Ledger Report"

    section_main_report_ids = fields.Many2many(
        string="Section Of", comodel_name='account.report',
        relation="account_report_general_section_rel",
        column1="sub_report_id", column2="main_report_id",
    )
    section_report_ids = fields.Many2many(
        string="Sections", comodel_name='account.report',
        relation="account_report_general_section_rel",
        column1="main_report_id", column2="sub_report_id",
    )
    name = fields.Char(
        string="General Ledger", default="General Ledger",
        required=True, translate=True,
    )
    initial_balance = fields.Boolean(
        string='Include Initial Balances',
        help='If you selected date, this field allow you to add a row '
             'to display the amount of debit/credit/balance that precedes '
             'the filter you\'ve set.',
    )
    sortby = fields.Selection(
        [('sort_date', 'Date'),
         ('sort_journal_partner', 'Journal & Partner')],
        string='Sort by', required=True, default='sort_date',
    )
    journal_ids = fields.Many2many(
        'account.journal',
        'account_report_general_ledger_journal_rel',
        'account_id', 'journal_id',
        string='Journals', required=True,
    )

    # ── NEW: Fleet filters ───────────────────────────────────────────────────
    fleet_project_id = fields.Many2one(
        'project.project',
        string='Project',
        help='Filter journal lines by this project (fleet_project_id).',
    )
    fleet_ref_project_id = fields.Many2one(
        'project.project',
        string='Ref Project',
        help='Filter journal lines by this ref project (fleet_ref_project_id).',
    )
    fleet_asset = fields.Char(
        string='Asset (License Plate)',
        help='Filter journal lines by vehicle license plate (fleet_asset). '
             'e.g. TN59CM205',
    )
    fleet_ref_asset = fields.Char(
        string='Ref Asset (License Plate)',
        help='Filter journal lines by ref vehicle license plate (fleet_ref_asset).',
    )

    # ─────────────────────────────────────────────
    # OVERRIDE check_report — pass fleet filters into context
    # ─────────────────────────────────────────────

    def check_report(self):
        """
        Override to include fleet filter fields in data['form']
        so they reach the report model and SQL query.
        """
        self.ensure_one()
        from odoo.tools.misc import get_lang
        data = {}
        data['ids'] = self.env.context.get('active_ids', [])
        data['model'] = self.env.context.get('active_model', 'ir.ui.menu')
        data['form'] = self.read([
            'date_from', 'date_to', 'journal_ids',
            'target_move', 'company_id',
            # NEW fleet filter fields
            'fleet_project_id', 'fleet_ref_project_id',
            'fleet_asset', 'fleet_ref_asset',
        ])[0]
        used_context = self._build_contexts(data)
        data['form']['used_context'] = dict(
            used_context, lang=get_lang(self.env).code
        )
        return self.with_context(
            discard_logo_check=True
        )._print_report(data)

    def _print_report(self, data):
        data = self.pre_print_report(data)
        data['form'].update(
            self.read(['initial_balance', 'sortby'])[0]
        )
        if (data['form'].get('initial_balance')
                and not data['form'].get('date_from')):
            raise UserError(_("You must define a Start Date"))
        records = self.env[data['model']].browse(data.get('ids', []))
        return self.env.ref(
            'base_accounting_kit.action_report_general_ledger'
        ).with_context(landscape=True).report_action(records, data=data)