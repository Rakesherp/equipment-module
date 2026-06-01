# -*- coding: utf-8 -*-
"""
fleet_account_move_line.py

Adds fleet dimension fields to account.move.line.

Design (matches requirement image):

  S.No | Account            | Asset      | Ref Asset   | Project | Ref Project | Dr   | Cr
   1   | Asset Rent Expense |            | TN59CM205   | Site A  |             | 2500 |
   2   | Asset Rent Income  | TN59CM205  |             |         | Site A      |      | 2500

Fields:
  fleet_asset          Char  - license plate on CREDIT/Income line  (Asset column)
  fleet_ref_asset      Char  - license plate on DEBIT/Expense line  (Ref Asset column)
  fleet_project_id     M2o   - project on DEBIT line                (Project column)
  fleet_ref_project_id M2o   - project on CREDIT line               (Ref Project column)

NOTE: We use plain Char fields for the vehicle license plate columns
(fleet_asset / fleet_ref_asset) rather than Many2one fields.
This avoids ORM type-mismatch errors when the posting code assigns
an integer ID vs the column expecting a string or vice-versa.
The posting code writes the license plate string directly.
"""
from odoo import models, fields


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    # ── Vehicle / Asset columns (stored as license plate string) ────────────
    # Populated by the journal posting methods — no compute needed.
    # Char is simpler and avoids integer vs string confusion with the ORM.

    fleet_asset = fields.Char(
        string='Asset',
        index=True,
        help='Vehicle license plate — populated on the Credit/Income line.',
    )
    fleet_ref_asset = fields.Char(
        string='Ref Asset',
        index=True,
        help='Vehicle license plate — populated on the Debit/Expense line.',
    )

    # ── Project dimension columns ────────────────────────────────────────────
    fleet_project_id = fields.Many2one(
        'project.project',
        string='Project',
        index=True,
        help='Standard project dimension. Set on the Debit/Expense line.',
    )
    fleet_ref_project_id = fields.Many2one(
        'project.project',
        string='Ref Project',
        index=True,
        help='Asset P&L reference project. Set on the Credit/Income line.',
    )