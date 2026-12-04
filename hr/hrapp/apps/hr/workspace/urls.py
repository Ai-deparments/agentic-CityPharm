# URL patterns of the workspace module (Settings → Integrations, Subscription, Notifications), mounted by
# hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    path("settings/integrations", views.integrations),
    path("settings/integrations/connect", views.integration_connect),
    path("settings/subscription", views.subscription),
    path("settings/subscription/subscribe", views.subscribe),
    path("settings/plans", views.plans),
    path("settings/billing", views.billing),
    path("settings/notifications", views.notifications),
    path("settings/notifications/save", views.notifications_save),
]
