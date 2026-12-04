# URL patterns of the onboarding lessons, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    path("lessons", views.lessons),
    path("lessons/summary", views.summary),
    path("lessons/options", views.options),
    path("lessons/assign", views.assign),
    path("lessons/<int:lesson_id>", views.lesson),
    path("lessons/<int:lesson_id>/reassign", views.reassign),
    path("lessons/<int:lesson_id>/cancel", views.cancel),
]
