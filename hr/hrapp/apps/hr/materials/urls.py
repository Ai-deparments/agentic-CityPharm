# URL patterns of the materials module (each HR agent's own files), mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    path("materials", views.materials),
    path("materials/upload", views.upload),
    path("materials/<int:material_id>/remove", views.remove),
]
