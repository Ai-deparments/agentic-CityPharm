# URL patterns of the rating, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    path("reyting", views.rating),
    path("reyting/<str:ref>", views.person),
]
