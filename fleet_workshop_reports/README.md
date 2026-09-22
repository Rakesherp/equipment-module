# Fleet Workshop Reports

Odoo 18 module for the three customer-style Excel reports:

1. Preventive Maintenance - Service Checksheet Status
2. Fuel Consumption Report
3. Daily Progress Report / Digital Logsheet

## Important field mapping

### Fuel Consumption

Actual Fuel Ltr/Hr:
`Fuel Issued (Ltr) / Running Hours`

Fuel Limit Ltr/Hr:
`fleet.vehicle.fuel_limit_ltr_hr`

Variance:
`(Actual Ltr/Hr - Limit Ltr/Hr) / Limit Ltr/Hr`

### Fields added because they are not present in the current model

- Vehicle: Fuel Limit (Ltr/Hr)
- Daily Log Sheet: Shift
- Daily Log Sheet: Defect Code
- Daily Log Sheet: Task / SCS

The report does not invent values for fields that are not available.

## Installation

Copy `fleet_workshop_reports` into the Odoo addons path, update Apps,
install the module, and open:

Fleet -> Fleet & Workshop Reports
