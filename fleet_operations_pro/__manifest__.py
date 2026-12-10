# -*- coding: utf-8 -*-
{
    'name': 'Fleet Operations Pro',
    'version': '18.0.0.0.3',
    'category': 'Operations/Fleet',
    'summary': 'Comprehensive Fleet Management System with Maintenance, and Analytics',
    'description':  """
Fleet Operations Pro
====================
A comprehensive fleet management system for Odoo 18 that includes:

Features:
- Vehicle Master Data Management with categories and status tracking
- Driver Management with license tracking and expiry alerts
- Fuel Management with consumption tracking
- Maintenance Management with service history
- Cost Tracking with category-wise analysis
- Compliance & Certificate Management with expiry reminders
- Rental/Contract Management with pricing and deposits
- Advanced Fuel Management with rental integration
- Toll Management
- Trip Management with Google Maps integration
- Automated Notifications & Activities
- Driver Behavior & Safety Tracking
- Preventive Maintenance Scheduling
- Dashboard & Analytics with KPIs
- Advanced Reporting

This module is standalone and does not depend on Odoo's base fleet module.
    """,
    'author': 'rvitsolutions',
    'website': 'https://rvitsolutions.odoo.com/services',
    'license': 'GPL-3',
    'depends': [
        'mail',
        'web',
        'stock',
        'account',
        'analytic',
        'project',
        'hr', 'core_upgrade'
    ],
    'data': [
        'security/fleet_security.xml',
        'security/fleet_security_rules.xml',
        'security/ir.model.access.csv',        
        'data/fleet_sequence.xml',
        'data/vehicle_category_data.xml',
        'data/vehicle_status_data.xml',
        'data/fuel_type_data.xml',
        'data/maintenance_type_data.xml',
        'data/cost_category_data.xml',
        'data/certificate_type_data.xml',
        'data/notification_config_data.xml',
        'data/notification_cron_data.xml',
        'data/maintenance_schedule_cron.xml',
        'data/insurance_cron.xml',
        'data/email_templates/email_template_data.xml',
        
        'views/violation_views.xml',
        'views/training_views.xml',
        'views/driver_views.xml',
        'views/fuel_log_views.xml',
        'views/fleet_log_sheet_views.xml',
        'views/fleet_log_sheet_api_fields_view.xml',
        'views/fleet_subassembly.xml',
        'views/maintenance_views.xml',
        'views/cost_views.xml',
        'views/certificate_views.xml',
        
        'wizard/fleet_fuel_log_wizard_views.xml',
        
        'views/toll_views.xml',
        'views/trip_views.xml',
        'views/notification_config_views.xml',
        'views/maintenance_schedule_views.xml',
        'views/rental_views.xml',

        'views/fleet_journal_items_views.xml',
        'views/fleet_odometer_type_views.xml',
        'views/fleet_asset_odometer_views.xml',
        'views/fleet_rent_config_views.xml',
        'views/fleet_settings_views.xml',
        'views/vehicle_views.xml',
        'views/fleet_menu_views.xml',
        'report/fleet_report_views.xml',
        'report/templates/rental_contract_report.xml',
        'views/dashboard_views.xml',
        'report/fleet_vehicle_cost_report_views.xml',
        'report/templates/vehicle_cost_report.xml',
    ],
    'demo': [
        'demo/vehicle_demo.xml',
        'demo/driver_demo_clean.xml',
        
        'demo/driver_assignment_demo.xml',
        'demo/driver_training_demo.xml',
        'demo/driver_violation_demo.xml',
        
        'demo/fuel_log_demo.xml',
        'demo/maintenance_demo.xml',
        'demo/maintenance_schedule_demo.xml',
        'demo/insurance_demo.xml',
        'demo/cost_demo.xml',
        'demo/certificate_demo.xml',
        
        'demo/rental_demo.xml',
        
        'demo/toll_location_demo.xml',
        'demo/toll_demo.xml',
        'demo/trip_demo.xml',
        
    ],
    'images': [
        'static/description/icon.png',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
    'assets': {
        'web.assets_backend': [
            'fleet_operations_pro/static/src/dashboard/fleet_dashboard.js',
            'fleet_operations_pro/static/src/dashboard/fleet_dashboard.xml',
            'fleet_operations_pro/static/src/dashboard/fleet_dashboard.scss',

            # 'fleet_operations_pro/static/src/dashboard/fleet_dashboard_cost_table.js',
            # 'fleet_operations_pro/static/src/dashboard/fleet_dashboard_cost_table.xml',
            # 'fleet_operations_pro/static/src/dashboard/fleet_dashboard_cost_table.scss',
        ],
    },
}

