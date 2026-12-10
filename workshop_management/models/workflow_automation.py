# -*- coding: utf-8 -*-
"""
workflow_automation.py

Full Workshop Workflow Automation
Triggered from:
  - Job Sheet form  →  "Run Full Workflow" button
  - Spare Part Allocation form  →  "Auto: Issue + Journal + Complete WO" button
  - Cron job (optional) for batch processing

Automates the 4 post-import steps from the workflow diagram:
  ┌─────────────────────────────────────────────────────────────────────┐
  │ 4b. STOCK CONSUME  — allocate + issue → stock.picking validated     │
  │ 4c. ACCOUNT POST   — journal entry Dr:Spare Expense / Cr:Stock Int  │
  │ 4a. WORK ORDER     — complete work order → odometer writeback        │
  │ ✅  JOB SHEET DONE — mark job sheet done → vehicle availability      │
  └─────────────────────────────────────────────────────────────────────┘
"""

import logging
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger(__name__)


class WorkshopWorkflowAutomation(models.TransientModel):
    """
    Wizard: runs the full workshop workflow for a selected Job Sheet.
    Shows a preview of what will be done and a confirmation button.
    """
    _name = 'workshop.workflow.automation'
    _description = 'Workshop Full Workflow Automation'

    job_sheet_id = fields.Many2one(
        'workshop.job.sheet',
        string='Job Sheet',
        required=True,
    )

    # ── Preview fields (computed) ─────────────────────────────────────────────
    allocation_count = fields.Integer(
        string='Allocations to Process',
        compute='_compute_preview',
    )
    work_order_count = fields.Integer(
        string='Work Orders to Complete',
        compute='_compute_preview',
    )
    already_done = fields.Boolean(
        string='Already Done',
        compute='_compute_preview',
    )
    skip_stock = fields.Boolean(
        string='Skip Stock Consumption',
        default=False,
        help='Skip step 4b — useful if stock was already issued manually.',
    )
    skip_journal = fields.Boolean(
        string='Skip Journal Posting',
        default=False,
        help='Skip step 4c — useful if accounts are not configured yet.',
    )
    skip_wo_complete = fields.Boolean(
        string='Skip Work Order Completion',
        default=False,
        help='Skip completing work orders — do it manually.',
    )
    summary = fields.Text(
        string='What will happen',
        compute='_compute_preview',
    )

    @api.depends('job_sheet_id')
    def _compute_preview(self):
        for rec in self:
            if not rec.job_sheet_id:
                rec.allocation_count = 0
                rec.work_order_count = 0
                rec.already_done = False
                rec.summary = ''
                continue

            js = rec.job_sheet_id
            allocs = self.env['spare.part.allocation'].search([
                ('job_sheet_id', '=', js.id),
                ('state', 'not in', ['cancel']),
            ])
            wos = self.env['workshop.work.order'].search([
                ('job_sheet_id', '=', js.id),
                ('state', 'not in', ['done', 'cancel']),
            ])
            rec.allocation_count = len(allocs)
            rec.work_order_count = len(wos)
            rec.already_done = (js.state == 'done')

            lines = [
                f"Job Sheet: {js.name}  |  Vehicle: {js.vehicle_id.name}",
                f"",
                f"Steps that will run:",
                f"  1. Diagnosis, demand and allocation are advanced when the root cause and parts are already filled in.",
                f"  4b. Stock Consume: {len(allocs)} allocation(s) → Issue + Stock Picking",
                f"  4c. Journal Post:  {len(allocs)} allocation(s) → Dr Spare Expense / Cr Stock Interim",
                f"  4a. Work Orders:   {len(wos)} work order(s) → Complete + odometer writeback",
                f"  ✅  Job Sheet → Done",
            ]
            if rec.already_done:
                lines.append(f"\n⚠️  Job Sheet is already Done. Re-running may skip some steps.")
            rec.summary = '\n'.join(lines)

    def _advance_upstream(self, job_sheet, results, errors):
        """Confirm and approve work that is already filled in, then raise parts."""
        if job_sheet.state == 'draft' and job_sheet.diagnosis_ids:
            job_sheet.state = 'diagnosis'

        for diagnosis in job_sheet.diagnosis_ids.filtered(lambda item: item.state != 'rejected'):
            try:
                if diagnosis.state == 'draft':
                    if not diagnosis.root_cause:
                        errors.append(
                            f'⚠️ Diagnosis {diagnosis.name} needs a root cause before it can be confirmed.'
                        )
                        continue
                    diagnosis.action_confirm()
                    results.append(f'✅ Diagnosis confirmed: {diagnosis.name}')
                if diagnosis.state == 'confirmed':
                    diagnosis.action_approve()
                    results.append(f'✅ Diagnosis approved: {diagnosis.name}')
                if diagnosis.state == 'approved' and not diagnosis.spare_demand_id:
                    if not diagnosis.line_ids:
                        errors.append(
                            f'⚠️ Diagnosis {diagnosis.name} has no parts, so no spare demand was created.'
                        )
                    else:
                        diagnosis.action_create_spare_demand()
                        results.append(f'✅ Spare demand created from {diagnosis.name}')
            except (ValidationError, UserError) as error:
                errors.append(f'⚠️ Diagnosis [{diagnosis.name}]: {str(error)[:120]}')

        if not job_sheet.diagnosis_ids:
            errors.append('⚠️ Create a diagnosis and enter the root cause before the workflow can continue.')

        if job_sheet.state == 'diagnosis' and job_sheet.diagnosis_ids.filtered(
            lambda item: item.state == 'approved'
        ):
            try:
                job_sheet.action_approve()
                results.append(f'✅ Job sheet approved: {job_sheet.name}')
            except (ValidationError, UserError) as error:
                errors.append(f'⚠️ Job sheet not approved: {str(error)[:120]}')

        demands = self.env['spare.part.demand'].search([
            ('job_sheet_id', '=', job_sheet.id),
            ('state', '!=', 'cancel'),
        ])
        for demand in demands:
            try:
                if demand.state == 'draft':
                    demand.action_approve()
                    results.append(f'✅ Demand approved: {demand.name}')
                if demand.state == 'approved':
                    existing = self.env['spare.part.allocation'].search([
                        ('demand_id', '=', demand.id),
                        ('state', '!=', 'cancel'),
                    ], limit=1)
                    if not existing:
                        demand.action_create_allocation()
                        results.append(f'✅ Allocation created from {demand.name}')
            except (ValidationError, UserError) as error:
                errors.append(f'⚠️ Demand [{demand.name}]: {str(error)[:120]}')

    def action_run_workflow(self):
        """
        Execute the full workflow for the selected Job Sheet.
        Returns a result wizard showing what was done.
        """
        self.ensure_one()
        if not self.env.user.has_group('workshop_management.group_workshop_manager'):
            raise UserError(_('Only a Workshop Manager can run the Full Workflow automation.'))
        js = self.job_sheet_id

        results = []
        errors = []

        _logger.info('=== Full Workflow Automation START: %s ===', js.name)
        self._advance_upstream(js, results, errors)

        # ── Step 4b: Stock Consumption ────────────────────────────────────────
        if not self.skip_stock:
            allocs = self.env['spare.part.allocation'].search([
                ('job_sheet_id', '=', js.id),
                ('state', 'not in', ['issued', 'cancel']),
            ])
            for alloc in allocs:
                try:
                    # Allocate first if still draft
                    if alloc.state == 'draft':
                        alloc.action_allocate()
                    # Issue — creates stock picking + validates
                    if alloc.state == 'allocated':
                        alloc.action_issue()
                    results.append(
                        f"✅ Stock issued: {alloc.name} "
                        f"({len(alloc.line_ids)} line(s))"
                    )
                    _logger.info('Stock issued: %s', alloc.name)
                except (ValidationError, UserError) as e:
                    msg = f"⚠️ Stock issue skipped [{alloc.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.warning(msg)
                except Exception as e:
                    msg = f"❌ Stock error [{alloc.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.error(msg)
        else:
            results.append('⏭ Stock Consumption: skipped by user')

        issued_demands = self.env['spare.part.demand'].search([
            ('job_sheet_id', '=', js.id),
            ('state', '=', 'approved'),
        ])
        for demand in issued_demands:
            try:
                demand.action_issue()
                results.append(f'✅ Demand issued: {demand.name}')
            except (ValidationError, UserError) as error:
                errors.append(f'⚠️ Demand not issued [{demand.name}]: {str(error)[:120]}')

        # ── Step 4c: Journal Posting ──────────────────────────────────────────
        if not self.skip_journal:
            allocs_for_journal = self.env['spare.part.allocation'].search([
                ('job_sheet_id', '=', js.id),
                ('state', '=', 'issued'),
                ('journal_posted', '=', False),
            ])
            for alloc in allocs_for_journal:
                try:
                    alloc.action_post_spare_journal()
                    results.append(
                        f"✅ Journal posted: {alloc.name} "
                        f"(Amount: {alloc.total_value:,.2f})"
                    )
                    _logger.info('Journal posted: %s', alloc.name)
                except (ValidationError, UserError) as e:
                    msg = f"⚠️ Journal skipped [{alloc.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.warning(msg)
                except Exception as e:
                    msg = f"❌ Journal error [{alloc.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.error(msg)
        else:
            results.append('⏭ Journal Posting: skipped by user')

        # ── Step 4a: Complete Work Orders ─────────────────────────────────────
        if not self.skip_wo_complete:
            wos = self.env['workshop.work.order'].search([
                ('job_sheet_id', '=', js.id),
                ('state', 'not in', ['done', 'cancel']),
            ])
            for wo in wos:
                try:
                    # Start if still draft
                    if wo.state == 'draft':
                        wo.action_start()
                    # Complete
                    if wo.state == 'in_progress':
                        wo.action_complete()
                    results.append(
                        f"✅ Work Order done: {wo.name}"
                    )
                    _logger.info('Work Order completed: %s', wo.name)
                except (ValidationError, UserError) as e:
                    msg = f"⚠️ WO skipped [{wo.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.warning(msg)
                except Exception as e:
                    msg = f"❌ WO error [{wo.name}]: {str(e)[:120]}"
                    errors.append(msg)
                    _logger.error(msg)
        else:
            results.append('⏭ Work Order Completion: skipped by user')

        # ── Final: Mark Job Sheet Done ────────────────────────────────────────
        try:
            if js.state not in ('done',):
                js.action_done()
            results.append(f"✅ Job Sheet {js.name}: Done")
            _logger.info('Job Sheet done: %s', js.name)
        except (ValidationError, UserError) as e:
            msg = f"⚠️ Job Sheet not marked done: {str(e)[:120]}"
            errors.append(msg)
            _logger.warning(msg)

        _logger.info('=== Full Workflow Automation END: %s ===', js.name)

        # ── Show result notification ──────────────────────────────────────────
        all_lines = results + (['', '--- WARNINGS/ERRORS ---'] + errors if errors else [])
        message = '\n'.join(all_lines)

        msg_type = 'warning' if errors else 'success'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': (
                    f'Workflow Complete — {len(errors)} warning(s)'
                    if errors else 'Workflow Completed Successfully'
                ),
                'message': message,
                'type': msg_type,
                'sticky': True,
                'next': {
                    'type': 'ir.actions.act_window',
                    'res_model': 'workshop.job.sheet',
                    'res_id': js.id,
                    'view_mode': 'form',
                    'target': 'current',
                },
            },
        }


class SparePartAllocationAutomation(models.Model):
    """
    Adds a single-click automation button on spare.part.allocation:
    Issue stock + post journal in one click.
    """
    _inherit = 'spare.part.allocation'

    def action_auto_issue_and_journal(self):
        """
        4b + 4c combined:
          1. Allocate (if draft)
          2. Issue stock → creates and validates stock picking
          3. Post journal entry → Dr Spare Expense / Cr Stock Interim
        """
        self.ensure_one()
        results = []
        errors = []

        # Allocate
        if self.state == 'draft':
            self.action_allocate()
            results.append('✅ Allocated')

        # Issue stock
        if self.state == 'allocated':
            try:
                self.action_issue()
                results.append(
                    f'✅ Stock issued — Transfer: {self.picking_id.name}'
                )
            except (ValidationError, UserError) as e:
                errors.append(f'⚠️ Stock issue: {str(e)[:200]}')

        # Post journal
        if self.state == 'issued' and not self.journal_posted:
            try:
                self.action_post_spare_journal()
                results.append(
                    f'✅ Journal posted: {self.move_id.name}'
                )
            except (ValidationError, UserError) as e:
                errors.append(
                    f'⚠️ Journal skipped: {str(e)[:200]}'
                )

        all_lines = results + (errors if errors else [])
        msg_type = 'warning' if errors else 'success'
        title = 'Done with warnings' if errors else 'Stock + Journal Complete'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': title,
                'message': '\n'.join(all_lines),
                'type': msg_type,
                'sticky': bool(errors),
            },
        }


class WorkshopWorkOrderAutomation(models.Model):
    """
    Adds batch complete action on work orders.
    """
    _inherit = 'workshop.work.order'

    def action_auto_complete_workflow(self):
        """
        Start + Complete in one click.
        Also triggers job sheet done if all WOs for this JS are done.
        """
        for rec in self:
            if rec.state == 'draft':
                rec.action_start()
            if rec.state == 'in_progress':
                rec.action_complete()

            # Check if all work orders for this job sheet are now done
            js = rec.job_sheet_id
            if js:
                pending_wos = self.env['workshop.work.order'].search([
                    ('job_sheet_id', '=', js.id),
                    ('state', 'not in', ['done', 'cancel']),
                ])
                if not pending_wos and js.state != 'done':
                    try:
                        js.action_done()
                        rec.message_post(
                            body=_(
                                'Job Sheet %s automatically marked Done '
                                '— all Work Orders complete.'
                            ) % js.name
                        )
                    except Exception as e:
                        _logger.warning(
                            'Could not auto-done job sheet %s: %s', js.name, e
                        )

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Work Order(s) Completed',
                'message': f'{len(self)} work order(s) completed.',
                'type': 'success',
                'sticky': False,
            },
        }


class WorkshopJobSheetAutomation(models.Model):
    """
    Adds the "Run Full Workflow" button on the Job Sheet form.
    """
    _inherit = 'workshop.job.sheet'

    workflow_status = fields.Selection([
        ('pending',    'Pending'),
        ('stock_done', 'Stock Issued'),
        ('journal_done', 'Journal Posted'),
        ('wo_done',    'WO Complete'),
        ('done',       'Fully Complete'),
    ], string='Workflow Status',
        compute='_compute_workflow_status',
        store=True,
    )

    @api.depends(
        'state',
        'work_order_ids.state',
    )
    def _compute_workflow_status(self):
        for rec in self:
            if rec.state == 'done':
                rec.workflow_status = 'done'
                continue

            wos = rec.work_order_ids
            allocs = self.env['spare.part.allocation'].search([
                ('job_sheet_id', '=', rec.id)
            ])

            all_wos_done = all(w.state == 'done' for w in wos) if wos else False
            any_journal = any(a.journal_posted for a in allocs)
            any_issued = any(a.state == 'issued' for a in allocs)

            if all_wos_done:
                rec.workflow_status = 'wo_done'
            elif any_journal:
                rec.workflow_status = 'journal_done'
            elif any_issued:
                rec.workflow_status = 'stock_done'
            else:
                rec.workflow_status = 'pending'

    def action_open_workflow_wizard(self):
        """Opens the full workflow automation wizard."""
        self.ensure_one()
        if not self.env.user.has_group('workshop_management.group_workshop_manager'):
            raise UserError(_('Only a Workshop Manager can run the Full Workflow automation.'))
        wizard = self.env['workshop.workflow.automation'].create({
            'job_sheet_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': f'Run Full Workflow — {self.name}',
            'res_model': 'workshop.workflow.automation',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_batch_workflow(self):
        """
        Batch: run full workflow for all selected job sheets
        without wizard confirmation. Used from list view.
        """
        if not self.env.user.has_group('workshop_management.group_workshop_manager'):
            raise UserError(_('Only a Workshop Manager can run the Full Workflow automation.'))
        for js in self:
            wizard = self.env['workshop.workflow.automation'].create({
                'job_sheet_id': js.id,
                'skip_stock': False,
                'skip_journal': False,
                'skip_wo_complete': False,
            })
            try:
                wizard.action_run_workflow()
            except Exception as e:
                _logger.error(
                    'Batch workflow failed for %s: %s', js.name, e
                )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'Batch Workflow',
                'message': f'Workflow processed for {len(self)} job sheet(s). Check chatter for details.',
                'type': 'info',
                'sticky': False,
            },
        }