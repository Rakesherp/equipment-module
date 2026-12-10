{
    "name": "Workshop Equipment Management",
    "version": "1.4",
    "depends": ["base", "stock", "mail", "project", "hr",
                "fleet_operations_pro", "product", "account"],
    "author": "Custom",
    "category": "Maintenance",
    "summary": "Equipment Workshop Management for Construction",
    "data": [
        'data/sequence.xml',
        "security/security.xml",
        "security/record_rules.xml",
        "security/ir.model.access.csv",
        "views/branch_views.xml",
        "views/job_sheet_views.xml",
        "views/work_order_views.xml",
        "views/workshop_diagnosis_views.xml",
        "views/spare_part_demand_views.xml",
        "views/spare_part_allocation_views.xml",
        "views/fleet_vehicle_views.xml",
        "views/workshop_menu.xml",
'views/workshop_dashboard_views.xml',
        # NEW: Work Order PDF report
        "report/report_work_order.xml",
        "views/workflow_automation_views.xml",
    ],
    'images': ['static/description/icon.png'],
    'license': 'OPL-1',
    'post_init_hook': 'post_init_hook',
    'uninstall_hook': 'uninstall_hook',
    'installable': True,
    'application': True,
     'assets': {'web.assets_backend': ['workshop_management/static/src/dashboard/workshop_dashboard.js',
                                       'workshop_management/static/src/dashboard/workshop_dashboard.xml',
                                       'workshop_management/static/src/dashboard/workshop_dashboard.scss'
                                       ]
                }
}