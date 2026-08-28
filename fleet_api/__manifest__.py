{
    'name': 'Fleet API Integration',
    'version': '18.0.1.0.0',
    'summary': 'Fetch data from API and log requests',
    'author': 'Subbarao',
    'category': 'Tools',
    'depends': ['base', 'mail', 'fleet_operations_pro'],
    'data': [
        'security/ir.model.access.csv',
        'views/api_log_views.xml',
        #'views/fuel_log_views.xml',
        'data/fleet_api_cron.xml',
        'data/api_credentials.xml',
    ],
    'license': 'LGPL-3',
    'installable': True,
    'application': False,
}