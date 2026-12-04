# URL patterns of the employees module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import account_link, views

urlpatterns = [
    path("employees", views.employees),
    path("employees/org-chart", views.org_chart),
    path("employees/<str:ref>", views.employee),
    path("employees/<str:ref>/update", views.update),
    path("employees/<str:ref>/status", views.status),
    path("employees/<str:ref>/delete", views.delete),
    path("employees/<str:ref>/web-account", account_link.web_account),
    path("employees/<str:ref>/job-timeline", views.job_timeline),
    path("employees/<str:ref>/contracts", views.contracts),
    path("employees/<str:ref>/documents", views.documents),
    path("employees/<str:ref>/photo", views.photo),
    path("employees/<str:ref>/photo/upload", views.upload_photo),
    path("employees/<str:ref>/photo/remove", views.remove_photo),
    path("employees/<str:ref>/documents/upload", views.upload_document),
    path("employees/<str:ref>/documents/<str:doc>/download", views.download_document),
    path("employees/<str:ref>/documents/<str:doc>/remove", views.remove_document),
]
