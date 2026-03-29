# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError
from datetime import timedelta


class FleetDriver(models.Model):
    _name = 'fleet.driver'
    _description = 'Fleet Driver'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'

    # Basic Information
    image = fields.Image(
        string='Driver Photo',
        max_width=1024,
        max_height=1024,
        help='Driver photo'
    )
    name = fields.Char(
        string='Driver Name',
        required=True,
        tracking=True,
        help='Full name of the driver'
    )
    code = fields.Char(
        string='Driver Code',
        help='Internal reference code for the driver'
    )
    active = fields.Boolean(
        string='Active',
        default=True,
        help='Uncheck to archive the driver'
    )
    
    # Contact Information
    email = fields.Char(
        string='Email',
        tracking=True
    )
    phone = fields.Char(
        string='Phone',
        tracking=True
    )
    mobile = fields.Char(
        string='Mobile',
        tracking=True
    )
    address = fields.Text(
        string='Address',
        help='Residential address'
    )
    
    # Partner Link (for standalone module, we don't link to HR employee)
    partner_id = fields.Many2one(
        'res.partner',
        string='Related Contact',
        help='Link to contact/partner record if needed'
    )
    
    user_id = fields.Many2one(
        'res.users',
        string='Related User',
        help='Link driver to Odoo user for portal/app access and security rules'
    )
    
    # License Information
    license_number = fields.Char(
        string='License Number',
        tracking=True,
        help='Driver\'s license number'
    )
    license_type = fields.Selection(
        [
            ('light', 'Light Vehicle'),
            ('heavy', 'Heavy Vehicle'),
            ('commercial', 'Commercial'),
            ('motorcycle', 'Motorcycle'),
            ('special', 'Special Equipment'),
        ],
        string='License Type',
        tracking=True,
        help='Type of driving license'
    )
    license_issue_date = fields.Date(
        string='License Issue Date',
        tracking=True
    )
    license_expiry_date = fields.Date(
        string='License Expiry Date',
        tracking=True,
        help='Date when the license expires'
    )
    license_status = fields.Selection(
        [
            ('valid', 'Valid'),
            ('expiring_soon', 'Expiring Soon'),
            ('expired', 'Expired'),
            ('suspended', 'Suspended'),
        ],
        string='License Status',
        compute='_compute_license_status',
        store=True,
        help='Current status of the driver\'s license'
    )
    days_until_expiry = fields.Integer(
        string='Days Until Expiry',
        compute='_compute_license_status',
        store=True,
        help='Number of days until license expires'
    )
    
    # Employment Information
    date_hired = fields.Date(
        string='Hire Date',
        tracking=True
    )
    date_terminated = fields.Date(
        string='Termination Date',
        tracking=True
    )
    employment_status = fields.Selection(
        [
            ('active', 'Active'),
            ('on_leave', 'On Leave'),
            ('terminated', 'Terminated'),
        ],
        string='Employment Status',
        default='active',
        tracking=True
    )
    
    # Driver Statistics & Performance
    total_trips = fields.Integer(
        string='Total Trips',
        compute='_compute_driver_stats',
        store=False,
        help='Total number of trips'
    )
    total_distance = fields.Float(
        string='Total Distance (km)',
        compute='_compute_driver_stats',
        store=False,
        help='Total distance driven in kilometers'
    )
    safety_score = fields.Float(
        string='Safety Score',
        compute='_compute_safety_score',
        store=False,
        digits=(5, 2),
        help='Driver safety score (0-100) based on violations and training'
    )
    
    # Relational Fields
    assignment_ids = fields.One2many(
        'fleet.driver.assignment',
        'driver_id',
        string='Vehicle Assignments',
        help='History of vehicle assignments'
    )
    current_assignment_id = fields.Many2one(
        'fleet.driver.assignment',
        string='Current Assignment',
        compute='_compute_current_assignment',
        store=False,
        help='Current active vehicle assignment'
    )
    current_vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Current Vehicle',
        compute='_compute_current_assignment',
        store=False,
        help='Currently assigned vehicle'
    )
    
    # Training & Certifications (Phase 3A)
    violation_ids = fields.One2many(
        'fleet.driver.violation',
        'driver_id',
        string='Violations',
        help='All violations for this driver'
    )
    violation_count = fields.Integer(
        string='Violations.',
        compute='_compute_violation_count',
        store=False,
        help='Number of violations'
    )
    total_violation_points = fields.Integer(
        string='Total Points',
        compute='_compute_total_violation_points',
        store=False,
        help='Total violation points accumulated'
    )
    training_ids = fields.One2many(
        'fleet.driver.training',
        'driver_id',
        string='Training Records',
        help='All training records for this driver'
    )
    training_count = fields.Integer(
        string='Training Sessions',
        compute='_compute_training_count',
        store=False,
        help='Number of training records'
    )
    completed_training_count = fields.Integer(
        string='Completed Training',
        compute='_compute_completed_training_count',
        store=False,
        help='Number of completed trainings'
    )
    
    # Assignments (Phase 1B)
    assignment_ids = fields.One2many(
        'fleet.driver.assignment',
        'driver_id',
        string='Vehicle Assignments',
        help='History of vehicle assignments for this driver'
    )
    assignment_count = fields.Integer(
        string='Assignments',
        compute='_compute_assignment_count',
        store=False,
        help='Number of vehicle assignments'
    )
    current_vehicle_id = fields.Many2one(
        'fleet.vehicle',
        string='Current Vehicle',
        compute='_compute_current_vehicle',
        store=False,
        help='Currently assigned vehicle (if any)'
    )
    
    # Company
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        required=True
    )
    
    # Notes
    notes = fields.Text(
        string='Notes',
        help='Additional information about the driver'
    )
    
    _sql_constraints = [
        ('license_number_unique', 'unique(license_number, company_id)', 
         'License number must be unique per company!'),
    ]
    
    @api.depends('license_expiry_date')
    def _compute_license_status(self):
        """Compute license status based on expiry date"""
        today = fields.Date.today()
        for driver in self:
            if not driver.license_expiry_date:
                driver.license_status = 'valid'
                driver.days_until_expiry = 0
            else:
                days_diff = (driver.license_expiry_date - today).days
                driver.days_until_expiry = days_diff
                
                if days_diff < 0:
                    driver.license_status = 'expired'
                elif days_diff <= 30:
                    driver.license_status = 'expiring_soon'
                else:
                    driver.license_status = 'valid'
    
    def _compute_current_assignment(self):
        """Get current active vehicle assignment"""
        for driver in self:
            current = self.env['fleet.driver.assignment'].search([
                ('driver_id', '=', driver.id),
                ('date_start', '<=', fields.Date.today()),
                '|',
                ('date_end', '=', False),
                ('date_end', '>=', fields.Date.today()),
            ], limit=1, order='date_start desc')
            
            driver.current_assignment_id = current.id if current else False
            driver.current_vehicle_id = current.vehicle_id.id if current else False
    
    def _compute_driver_stats(self):
        """Compute driver statistics - will be implemented with trip logs in Phase 2D"""
        for driver in self:
            driver.total_trips = 0
            driver.total_distance = 0.0
    
    def _compute_training_count(self):
        """Compute training count"""
        for driver in self:
            driver.training_count = len(driver.training_ids) if hasattr(driver, 'training_ids') else 0
    
    def _compute_violation_count(self):
        """Compute violation count"""
        for driver in self:
            driver.violation_count = len(driver.violation_ids) if hasattr(driver, 'violation_ids') else 0
    
    @api.depends('violation_ids', 'violation_ids.points')
    def _compute_total_violation_points(self):
        """Calculate total violation points"""
        for driver in self:
            if hasattr(driver, 'violation_ids'):
                driver.total_violation_points = sum(driver.violation_ids.mapped('points'))
            else:
                driver.total_violation_points = 0
    
    @api.depends('training_ids', 'training_ids.completion_status')
    def _compute_completed_training_count(self):
        """Count completed trainings"""
        for driver in self:
            if hasattr(driver, 'training_ids'):
                driver.completed_training_count = len(driver.training_ids.filtered(lambda t: t.completion_status == 'completed'))
            else:
                driver.completed_training_count = 0
    
    @api.depends('violation_ids', 'violation_ids.severity', 'violation_ids.status',
                  'training_ids', 'training_ids.completion_status',
                 'training_ids.completion_date')
    def _compute_safety_score(self):
        """
        Calculate safety score (0-100) based on:
        - Violations (reduce score based on severity)
        - Training completions (increase score)
        - Time decay for old violations (violations older than 1 year count 50%)
        Base score: 100
        """
        for driver in self:
            score = 100.0
            today = fields.Date.today()
            one_year_ago = today - timedelta(days=365)
            
            # Deduct points for violations
            if hasattr(driver, 'violation_ids'):
                active_violations = driver.violation_ids.filtered(
                    lambda v: v.status in ['open', 'resolved'] and v.violation_date
                )
                
                for violation in active_violations:
                    # Calculate time decay factor (violations older than 1 year count 50%)
                    decay_factor = 1.0
                    if violation.violation_date < one_year_ago:
                        decay_factor = 0.5
                    
                    # Deduct points based on severity (matching actual violation model)
                    severity_points = {
                        'low': 2,
                        'medium': 5,
                        'high': 10,
                        'critical': 15,
                    }
                    deduction = severity_points.get(violation.severity, 5) * decay_factor
                    score -= deduction
            
            # Add points for completed trainings (max 20 points bonus)
            if hasattr(driver, 'training_ids'):
                recent_trainings = driver.training_ids.filtered(
                    lambda t: t.completion_status == 'completed' and 
                             t.completion_date and 
                             t.completion_date >= one_year_ago
                )
                training_bonus = min(len(recent_trainings) * 2, 20)
                score += training_bonus
            
            # Ensure score is between 0 and 100
            driver.safety_score = max(0.0, min(100.0, score))
    
    @api.depends('assignment_ids')
    def _compute_assignment_count(self):
        """Count vehicle assignments"""
        for driver in self:
            driver.assignment_count = len(driver.assignment_ids)
    
    @api.depends('assignment_ids.is_active', 'assignment_ids.vehicle_id')
    def _compute_current_vehicle(self):
        """Get currently assigned vehicle"""
        for driver in self:
            active_assignment = driver.assignment_ids.filtered(lambda a: a.is_active)
            driver.current_vehicle_id = active_assignment[0].vehicle_id if active_assignment else False
    
    @api.constrains('license_expiry_date', 'license_issue_date')
    def _check_license_dates(self):
        """Validate license dates"""
        for driver in self:
            if driver.license_issue_date and driver.license_expiry_date:
                if driver.license_expiry_date < driver.license_issue_date:
                    raise ValidationError(_('License expiry date cannot be before issue date'))
    
    @api.constrains('date_hired', 'date_terminated')
    def _check_employment_dates(self):
        """Validate employment dates"""
        for driver in self:
            if driver.date_hired and driver.date_terminated:
                if driver.date_terminated < driver.date_hired:
                    raise ValidationError(_('Termination date cannot be before hire date'))
    
    @api.model
    def _cron_check_license_expiry(self):
        """Scheduled action to check license expiry and create activities"""
        today = fields.Date.today()
        reminder_days = [30, 60, 90]  # Days before expiry to create reminders
        
        for days in reminder_days:
            expiry_date = today + timedelta(days=days)
            drivers = self.search([
                ('active', '=', True),
                ('license_expiry_date', '=', expiry_date),
                ('license_status', '!=', 'expired'),
            ])
            
            for driver in drivers:
                # Check if activity already exists
                existing_activity = self.env['mail.activity'].search([
                    ('res_id', '=', driver.id),
                    ('res_model_id', '=', self.env.ref('fleet_operations_pro.model_fleet_driver').id),
                    ('summary', 'ilike', 'License Expiry'),
                ], limit=1)
                
                if not existing_activity:
                    driver.activity_schedule(
                        'mail.mail_activity_data_todo',
                        summary=_('Driver License Expiring Soon'),
                        note=_(f'Driver {driver.name}\'s license will expire in {days} days on {driver.license_expiry_date}'),
                        date_deadline=expiry_date,
                    )
    
    def action_assign_vehicle(self):
        """Action to assign a vehicle to driver"""
        self.ensure_one()
        return {
            'name': _('Assign Vehicle'),
            'type': 'ir.actions.act_window',
            'res_model': 'fleet.driver.assignment',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_driver_id': self.id},
        }
    
    def name_get(self):
        """Custom name display"""
        result = []
        for driver in self:
            if driver.code:
                name = f"[{driver.code}] {driver.name}"
            else:
                name = driver.name
            result.append((driver.id, name))
        return result

