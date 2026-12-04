# URL patterns of the comms module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views

urlpatterns = [
    # notifications — always the caller's own
    path("notifications", views.notifications),
    path("notifications/read-all", views.notifications_read_all),
    path("notifications/preferences", views.preferences),
    path("notifications/<int:notification_id>/read", views.notification_read),
    # messages — participants only (section `messages`)
    path("messages/conversations", views.threads),
    path("messages/conversations/<int:thread_id>", views.thread),
    path("messages/conversations/<int:thread_id>/messages", views.thread_messages),
    path("messages/conversations/<int:thread_id>/send", views.thread_send),
    path("messages/conversations/<int:thread_id>/read", views.thread_read),
    path("messages/<int:message_id>/react", views.message_react),
    # help center
    path("help/faqs", views.faqs),
    path("help/faqs/<int:faq_id>/like", views.faq_like),
    path("help/tickets", views.tickets),
    path("help/tickets/<int:ticket_id>/status", views.ticket_status),
]
