PERMISSIONS = [
    {'key': 'requests.view', 'group': 'Repair requests', 'label': 'View repair requests'},
    {'key': 'requests.edit', 'group': 'Repair requests', 'label': 'Change status, assign, add notes'},
    {'key': 'requests.export', 'group': 'Repair requests', 'label': 'Export requests (CSV)'},
    {'key': 'requests.delete', 'group': 'Repair requests', 'label': 'Delete requests'},
    {'key': 'analytics.view', 'group': 'Analytics', 'label': 'View analytics'},
    {'key': 'reviews.view', 'group': 'Reviews', 'label': 'View reviews'},
    {'key': 'reviews.moderate', 'group': 'Reviews', 'label': 'Approve, hide, reply, add, delete reviews'},
    {'key': 'users.view', 'group': 'Users', 'label': 'View users'},
    {'key': 'users.manage', 'group': 'Users', 'label': 'Create, edit, disable users, reset passwords'},
    {'key': 'roles.manage', 'group': 'Roles & access', 'label': 'Edit roles and permissions'},
    {'key': 'activity.view', 'group': 'Activity', 'label': 'View activity log'},
]
ALL = [p['key'] for p in PERMISSIONS]

DEFAULT_ROLES = [
    {'name': 'Owner', 'description': 'Full access. Cannot be edited.', 'permissions': ALL, 'is_system': 1},
    {'name': 'Manager', 'description': 'Runs day-to-day operations.',
     'permissions': [k for k in ALL if k not in ('roles.manage', 'users.manage')], 'is_system': 0},
    {'name': 'Dispatcher', 'description': 'Handles incoming repair requests.',
     'permissions': ['requests.view', 'requests.edit', 'reviews.view'], 'is_system': 0},
    {'name': 'Viewer', 'description': 'Read-only access.',
     'permissions': ['requests.view', 'analytics.view', 'reviews.view'], 'is_system': 0},
]
