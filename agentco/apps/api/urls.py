"""The client apps' API: every address is an endpoint of views.api (GET /v1/openapi.json lists them), and on the
seller's front Meta's Instagram webhook, amoCRM's Salesbot and the company's Telegram account's bridge
(agentco/apps/seller/webhook.py)."""

from django.urls import path

from agentco.apps.seller import webhook

from .views import api

urlpatterns = [
    path("webhook/instagram", webhook.instagram),           # the seller desk's Instagram webhook (its front only)
    path("webhook/amocrm", webhook.amocrm),                 # amoCRM's Salesbot asking the seller (its front only)
    path("webhook/telegram-account", webhook.telegram_account),   # the company's Telegram account (its front only)
    path("made/<str:name>", webhook.made),                  # a picture the seller made, for Instagram (its front only)
    path("", api.urls),
]

handler404 = "agentco.apps.api.views.not_found"
handler500 = "agentco.apps.api.views.server_error"
