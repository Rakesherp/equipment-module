# -*- coding: utf-8 -*-
{
    'name': 'TK Construction Management - Extended (VO, RA Billing, Safety, Maintenance)',
    'version': '18.0.1.0.0',
    'category': 'Construction',
    'summary': 'Variation Orders, Client RA Billing, Site Attendance, Safety, Document Control, '
               'Budget Baseline, Cost Overrun Alerts and full Equipment/Asset Maintenance suite '
               'for TK Construction Management.',
    'description': """
TK Construction Management - Extended
======================================
Adds the following on top of tk_construction_management:

1. Change Orders / Variation Orders (VO) with client sign-off and automatic push into the project budget.
2. Client RA Bill (progress invoicing) against certified measurement, with retention and client invoicing.
3. Daily Site Labour Attendance & Productivity tracking (own + contract labour).
4. Safety Incident / Near-Miss management with investigation and corrective/preventive action workflow.
5. Drawing / Document version control with revision history and approval.
6. Budget Baseline vs Revised Budget tracking with variance reporting.
7. Automated Cost Overrun Alerting (configurable warning/critical thresholds, activities to responsible users).
8. Full Construction Equipment & Asset Maintenance suite:
   - Asset/Equipment Master, categories, site transfer history, meter readings
   - Daily Inspection & configurable checklist templates (auto-raises breakdown requests on critical failure)
   - Breakdown Maintenance (Request -> Diagnosis -> Work Order -> Approval chain -> Closure)
   - Preventive Maintenance (time- and usage-based schedules, auto-generated requests)
   - Spare Parts (stock-integrated) & External Vendor Service (PO + Vendor Bill)
   - Cost, Utilization & Maintenance Analytics (MTBF, MTTR, cost/hour, availability %)
""",
    'author': 'Vinoth Jothirajan',
    'website': '',
    'license': 'LGPL-3',
    'depends': [
        'tk_construction_management',
        'mail',
        'project',
        'hr',
        'stock',
        'purchase',
        'account',
    ],
    'data': [
        'security/groups.xml',
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'data/cron.xml',
        'views/variation_order_views.xml',
        'views/client_ra_bill_views.xml',
        'views/budget_baseline_views.xml',
        'views/cost_overrun_views.xml',
        'views/site_attendance_views.xml',
        'views/safety_incident_views.xml',
        'views/document_version_views.xml',
        'views/equipment_views.xml',
        'views/inspection_views.xml',
        'views/maintenance_views.xml',
        'views/vendor_service_views.xml',
        'views/preventive_maintenance_views.xml',
        'views/menus.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
