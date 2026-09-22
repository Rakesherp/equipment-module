{
    "name": "Fleet Workshop Reports",
    "version": "18.0.1.0.0",
    "category": "Operations/Fleet",
    "summary": "Customer-style Fleet and Workshop operational reports",
    "description": """
Fleet Workshop Reports
======================
Excel reports based on the customer sample formats:
- Preventive Maintenance - Service Checksheet Status
- Fuel Consumption Report
- Daily Progress Report / Digital Logsheet

This module extends the existing Fleet models only where customer report
fields are not available in the current application.
""",
    "author": "Custom Development",
    "license": "LGPL-3",
    "depends": [
        "fleet_operations_pro",
        "project",
        "mail",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/fleet_report_views.xml",
        "views/fleet_vehicle_views.xml",
        "views/fleet_log_sheet_views.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}
