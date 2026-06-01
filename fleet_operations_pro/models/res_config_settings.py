# -*- coding: utf-8 -*-
"""
res_config_settings.py

Adds Fleet Accounting configuration to Settings → Fleet → Accounting.
All values are stored as ir.config_parameter keys and read by journal
posting methods across fleet.rental.contract, fleet.fuel.log,
fleet.maintenance, workshop.spare.part.allocation, and fleet.log.sheet.

Parameter keys used:
  fleet.rental_receivable_account_id
  fleet.rental_income_account_id
  fleet.rental_journal_id
  fleet.fuel_expense_account_id
  fleet.fuel_payable_account_id
  fleet.fuel_journal_id
  fleet.maintenance_expense_account_id
  fleet.maintenance_payable_account_id
  fleet.maintenance_journal_id
  fleet.spare_expense_account_id
  fleet.spare_stock_interim_account_id
  fleet.spare_journal_id
  fleet.rent_expense_account_id
  fleet.rent_income_account_id
"""
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # ── RENTAL INCOME ─────────────────────────────────────────────────────────
    fleet_rental_receivable_account_id = fields.Many2one(
        'account.account',
        string='Rental Receivable Account',
        config_parameter='fleet.rental_receivable_account_id',
        help='Dr side of rental posting. e.g. Trade Receivables',
    )
    fleet_rental_income_account_id = fields.Many2one(
        'account.account',
        string='Rental Income Account',
        config_parameter='fleet.rental_income_account_id',
        help='Cr side with Ref Project dimension. e.g. Asset Rent Income',
    )
    fleet_rental_journal_id = fields.Many2one(
        'account.journal',
        string='Asset Rent Journal',
        config_parameter='fleet.rental_journal_id',
        help='Journal used for rental income and log sheet rent entries.',
    )

    # ── FUEL EXPENSE ──────────────────────────────────────────────────────────
    fleet_fuel_expense_account_id = fields.Many2one(
        'account.account',
        string='Fuel Expense Account',
        config_parameter='fleet.fuel_expense_account_id',
        help='Dr side on fuel issue. e.g. Fuel & Lubricants',
    )
    fleet_fuel_payable_account_id = fields.Many2one(
        'account.account',
        string='Fuel Payable / Cash Account',
        config_parameter='fleet.fuel_payable_account_id',
        help='Cr side on fuel issue. e.g. Accounts Payable or Cash',
    )
    fleet_fuel_journal_id = fields.Many2one(
        'account.journal',
        string='Fuel Journal',
        config_parameter='fleet.fuel_journal_id',
    )

    # ── MAINTENANCE EXPENSE ───────────────────────────────────────────────────
    fleet_maintenance_expense_account_id = fields.Many2one(
        'account.account',
        string='Maintenance Expense Account',
        config_parameter='fleet.maintenance_expense_account_id',
        help='Dr side on maintenance. e.g. Repairs & Maintenance',
    )
    fleet_maintenance_payable_account_id = fields.Many2one(
        'account.account',
        string='Maintenance Payable Account',
        config_parameter='fleet.maintenance_payable_account_id',
        help='Cr side on maintenance. e.g. Accounts Payable',
    )
    fleet_maintenance_journal_id = fields.Many2one(
        'account.journal',
        string='Maintenance Journal',
        config_parameter='fleet.maintenance_journal_id',
    )

    # ── SPARE PARTS EXPENSE ───────────────────────────────────────────────────
    fleet_spare_expense_account_id = fields.Many2one(
        'account.account',
        string='Spare Parts Expense Account',
        config_parameter='fleet.spare_expense_account_id',
        help='Dr side on spare issue. e.g. Spare Parts Consumption',
    )
    fleet_spare_stock_interim_account_id = fields.Many2one(
        'account.account',
        string='Stock Interim Account (Spares)',
        config_parameter='fleet.spare_stock_interim_account_id',
        help='Cr side when spares are consumed from stock.',
    )
    fleet_spare_journal_id = fields.Many2one(
        'account.journal',
        string='Spare Parts Journal',
        config_parameter='fleet.spare_journal_id',
    )

    # ── LOG SHEET RENT ────────────────────────────────────────────────────────
    fleet_rent_expense_account_id = fields.Many2one(
        'account.account',
        string='Asset Rent Expense Account',
        config_parameter='fleet.rent_expense_account_id',
        help='Dr side of log sheet rent posting. e.g. Asset Rent Expense',
    )
    fleet_rent_income_account_id = fields.Many2one(
        'account.account',
        string='Asset Rent Income Account',
        config_parameter='fleet.rent_income_account_id',
        help='Cr side with Ref Project dimension. e.g. Asset Rent Income',
    )
