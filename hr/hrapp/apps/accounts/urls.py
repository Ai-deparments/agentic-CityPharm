"""/api/auth/…: signing in, and the web accounts (docs/web-access.md). Any other address answers 404."""

from django.urls import path

from . import views

urlpatterns = [
    path("state", views.state),
    path("me", views.me),
    path("sessions", views.sessions),
    path("login", views.login),
    path("sso", views.sso),
    path("logout", views.logout),
    path("password", views.password),
    path("users", views.users),
    path("users/<int:user_id>", views.user),
    path("users/<int:user_id>/password", views.user, {"action": "password"}),
    path("users/<int:user_id>/signout", views.user, {"action": "signout"}),
    path("roles", views.roles),
]
