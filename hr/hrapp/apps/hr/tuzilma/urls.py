# URL patterns of the org chart canvas, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    path("tuzilma", views.canvas),
    path("tuzilma/save", views.save),
    path("tuzilma/formula-check", views.formula_check),
    path("tuzilma/import", views.odoo_import),
    path("tuzilma/sync", views.odoo_sync),
]
