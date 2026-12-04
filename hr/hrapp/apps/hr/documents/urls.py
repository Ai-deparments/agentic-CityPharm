# URL patterns of the documents module (documents, news, checklists), mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import tma_tasks, views

urlpatterns = [
    # shared folders (hr.documents_module)
    path("documents/folders", views.folders),
    path("documents/folders/create", views.folder_create),
    path("documents/folders/<int:folder_id>", views.folder),
    path("documents/folders/<int:folder_id>/files", views.folder_files),
    path("documents/folders/<int:folder_id>/upload", views.folder_upload),
    path("documents/folders/<int:folder_id>/download", views.folder_download),          # the folder as a zip
    path("documents/folders/<int:folder_id>/<str:action>", views.folder_action),       # update · share · delete
    path("documents/files/<int:file_id>/download", views.file_download),
    path("documents/files/<int:file_id>/<str:action>", views.file_action),             # rename · delete
    # employee documents (hr.documents)
    path("documents/employees/<int:employee_id>/files", views.employee_files),
    path("documents/employees/<int:employee_id>/upload", views.employee_upload),
    # news (hr.news)
    path("news", views.news),
    path("news/create", views.news_create),
    path("news/<int:article_id>", views.news_one),
    path("news/<int:article_id>/<str:action>", views.news_action),                     # update · delete
    # checklists (hr.checklists; own to-dos: any session)
    path("checklists/todos", views.todos),
    path("checklists/tasks", views.tasks),                                               # every task (Vazifalar), filtered
    path("checklists/tasks/create", views.task_create),                                  # a task by hand
    path("checklists/tasks/bulk", views.tasks_bulk),                                     # one action on many tasks
    path("checklists/tasks/undo", views.tasks_undo),                                     # «Bekor qilish»: undo a batch
    path("checklists/tasks/<int:task_id>", views.task_one),                              # one task: row, journal, rights
    path("checklists/people/<str:employee_id>", views.person),                           # one person's tasks and runs
    path("checklists/tasks/<int:task_id>/<str:action>", views.task_action),            # complete · update · delete · edit · comment
    path("checklists/runs", views.runs),
    path("checklists/runs/start", views.run_start),
    path("checklists/runs/<int:run_id>", views.run_one),
    path("checklists/runs/<int:run_id>/<str:action>", views.run_action),               # update · tasks
    path("checklists/templates", views.templates),
    path("checklists/templates/create", views.template_create),
    path("checklists/templates/<int:template_id>", views.template_one),
    path("checklists/templates/<int:template_id>/tasks", views.template_tasks),
    path("checklists/templates/<int:template_id>/tasks/create", views.template_action, {"action": "tasks"}),
    path("checklists/templates/<int:template_id>/<str:action>", views.template_action),  # update · delete · reorder
    path("checklists/template-tasks/reorder", views.template_tasks_reorder),
    path("checklists/template-tasks/<int:task_id>/<str:action>", views.template_task_action),  # update · delete
    # the Mini App: one's own tasks (tma_tasks.py; Telegram initData, never the web session)
    path("tma/tasks", tma_tasks.tasks),
    path("tma/tasks/<int:task_id>/done", tma_tasks.task_done),
]
