# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

# UOM priority used when multiple configs match (lower = higher priority)
RENT_UOM_PRIORITY = {
    'load': 1,
    'day': 2,
    'km': 3,
    'hr': 4,
}


class FleetRentConfig(models.Model):
    """
    Asset Rent Configuration — price list for internal asset rent.

    Auto-selection rule (applied by fleet.log.sheet):
      WHERE:
        - company   = current company
        - vehicle   = current vehicle
        - project   = current project  OR  project is blank (wildcard)
        - valid_from <= log sheet date

      ORDER BY (Python sort — most specific first):
        1. project-specific before blank
        2. most recent valid_from
        3. UOM priority: Load > Day > Km > Hr

      → First record after sort is used.
    """
    _name = 'fleet.rent.config'
    _description = 'Fleet Asset Rent Configuration'
    _order = 'vehicle_id, project_id desc, valid_from desc'

    name = fields.Char(
        string='Reference',
        compute='_compute_name',
        store=True,
    )

    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )
    project_id = fields.Many2one(
        'project.project',
        string='Project',
        help='Leave blank for a company-wide default rate (applies to all projects).',
    )
    vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Asset / Vehicle',
        required=True,
        ondelete='cascade',
    )
    valid_from = fields.Date(
        string='Valid From',
        required=True,
        default=fields.Date.today,
    )
    rent_uom = fields.Selection([
        ('load', 'Load (m³ / Trip)'),
        ('day', 'Day'),
        ('km', 'Kilometer'),
        ('hr', 'Hour'),
    ], string='Rent UOM', required=True, default='day')
    unit_rent = fields.Monetary(
        string='Unit Rent',
        required=True,
        currency_field='currency_id',
        help='Rent amount per unit (per day / per km / per hour / per load).',
    )
    currency_id = fields.Many2one(
        'res.currency',
        default=lambda self: self.env.company.currency_id,
        required=True,
    )
    active = fields.Boolean(default=True)
    notes = fields.Text()

    _sql_constraints = [
        ('rent_positive', 'CHECK(unit_rent >= 0)', 'Unit rent must be positive!'),
    ]

    # ─────────────────────────────────────────────
    # CONSTRAINTS
    # ─────────────────────────────────────────────
    @api.depends('vehicle_id', 'valid_from')
    def _compute_name(self):
        """Generate reference name"""
        for record in self:
            if record.vehicle_id:
                name = f"{record.vehicle_id.grouping_sensor}"
                if record.valid_from:
                    name += f" ({record.valid_from})"
                record.name = name
            else:
                record.name = 'New'

    @api.constrains('valid_from', 'vehicle_id', 'project_id', 'rent_uom', 'company_id')
    def _check_no_duplicate(self):
        for rec in self:
            duplicate = self.search([
                ('company_id', '=', rec.company_id.id),
                ('vehicle_id', '=', rec.vehicle_id.id),
                ('project_id', '=', rec.project_id.id if rec.project_id else False),
                ('rent_uom', '=', rec.rent_uom),
                ('valid_from', '=', rec.valid_from),
                ('active', '=', True),
                ('id', '!=', rec.id),
            ], limit=1)
            if duplicate:
                raise ValidationError(
                    _('A rent config already exists for Vehicle "%s", '
                      'Project "%s", UOM "%s", Valid From "%s".')
                    % (
                        rec.vehicle_id.name,
                        rec.project_id.name if rec.project_id else 'All Projects',
                        rec.rent_uom,
                        rec.valid_from,
                    )
                )

    # ─────────────────────────────────────────────
    # SMART SELECTION
    # ─────────────────────────────────────────────

    @api.model
    def _get_best_config(self, vehicle, project, date, company):
        """
        Returns the single best-matching fleet.rent.config record,
        or an empty recordset if none found.

        Called by fleet.log.sheet._compute_rent_config().
        """
        if not vehicle or not date:
            return self.browse()

        domain = [
            ('company_id', '=', company.id),
            ('vehicle_id', '=', vehicle.id),
            ('valid_from', '<=', date),
            ('active', '=', True),
        ]
        if project:
            domain += ['|',
                       ('project_id', '=', project.id),
                       ('project_id', '=', False)]
        else:
            domain += [('project_id', '=', False)]

        candidates = self.search(domain)
        if not candidates:
            return self.browse()

        def sort_key(r):
            has_project = 1 if r.project_id else 0
            uom_priority = RENT_UOM_PRIORITY.get(r.rent_uom, 99)
            return (-has_project, -r.valid_from.toordinal(), uom_priority)

        sorted_configs = sorted(candidates, key=sort_key)
        return sorted_configs[0] if sorted_configs else self.browse()

    # ─────────────────────────────────────────────
    # DISPLAY NAME
    # ─────────────────────────────────────────────

    def name_get(self):
        result = []
        for rec in self:
            proj = rec.project_id.name if rec.project_id else 'All Projects'
            name = (
                f"{rec.vehicle_id.name} | {proj} | "
                f"{rec.rent_uom} @ {rec.unit_rent} | from {rec.valid_from}"
            )
            result.append((rec.id, name))
        return result
