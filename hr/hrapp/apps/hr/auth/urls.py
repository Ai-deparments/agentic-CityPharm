# URL patterns of the auth module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from hrapp.apps.hr.auth import views

urlpatterns = [
    path("me", views.me),                                            # GET  /api/hr/me
    path("roles", views.roles),                                      # GET  /api/hr/roles
    path("roles/<int:role_id>", views.role),                         # GET  /api/hr/roles/<id>
    path("roles/<int:role_id>/permissions", views.role_permissions),  # POST /api/hr/roles/<id>/permissions
    path("roles/<int:role_id>/scope", views.role_scope),             # POST /api/hr/roles/<id>/scope
    path("users", views.users),                                      # GET  /api/hr/users
]
