from . import models


def post_init_hook(env):
    """Rebuild the fleet cost view now that workshop tables exist.

    Fleet Operations Pro is a dependency, so its report view is created first
    and cannot query workshop_work_order on a new database.
    """
    env['fleet.vehicle.cost.report'].init()


def uninstall_hook(env):
    """Drop the workshop dependency from the fleet cost view before tables go.

    PostgreSQL would otherwise CASCADE-drop fleet_vehicle_cost_report.
    """
    env['fleet.vehicle.cost.report']._create_cost_report_view(include_workshop=False)
