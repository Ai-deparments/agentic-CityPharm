# URL patterns of the recruitment module, mounted by hrapp/apps/hr/api.py under /api/hr/.
from django.urls import path

from . import views
from .yollash import live_views
from .yollash import views as yollash
from .zaxira import views as zaxira

urlpatterns = [
    path("recruitment/jobs", views.jobs),
    path("recruitment/jobs/create", views.job_create),
    path("recruitment/jobs/<str:job_id>", views.job),
    path("recruitment/jobs/<str:job_id>/board", views.job_board),
    path("recruitment/jobs/<str:job_id>/update", views.job_update),
    path("recruitment/jobs/<str:job_id>/status", views.job_status),
    path("recruitment/jobs/<str:job_id>/delete", views.job_delete),
    path("recruitment/stages", views.stages),
    path("recruitment/stages/create", views.stage_create),
    path("recruitment/stages/reorder", views.stages_reorder),
    path("recruitment/stages/<str:stage_id>/<str:action>", views.stage_action),
    path("recruitment/candidates", views.candidates),
    path("recruitment/candidates/create", views.candidate_create),
    path("recruitment/candidates/bulk", views.candidates_bulk),
    path("recruitment/candidates/bulk-move", views.candidates_bulk_move),
    path("recruitment/candidates/from-cv", views.candidate_from_cv),                     # multipart: one CV → a candidate
    path("recruitment/candidates/<str:candidate_id>/files/<str:kind>/upload", views.candidate_file_upload),
    path("recruitment/candidates/<str:candidate_id>/files/<str:kind>/download", views.candidate_file_download),
    path("recruitment/candidates/<str:candidate_id>", views.candidate),
    path("recruitment/candidates/<str:candidate_id>/<str:action>", views.candidate_action),
    path("recruitment/activities", views.activities),
    path("recruitment/tags", views.tags),
    path("recruitment/tags/create", views.tag_create),
    path("recruitment/tags/<str:tag_id>/<str:action>", views.tag_action),
    path("recruitment/templates", views.templates),
    path("recruitment/templates/create", views.template_create),
    path("recruitment/templates/<str:template_id>/<str:action>", views.template_action),
    # recruiting (yollash): the candidate bot's cards, the reserve, the outreach queue, its settings and sources
    # the recruiter seen live (yollash/live.py): the snapshot, one candidate's panel, server-sent events
    path("recruitment/live", live_views.live_snapshot),
    path("recruitment/live/stream", live_views.live_stream_view),
    path("recruitment/live/<str:candidate_id>", live_views.live_card),
    path("recruitment/inbound", yollash.inbound),
    path("recruitment/reserve", yollash.reserve),
    path("recruitment/cards/<str:candidate_id>", yollash.card),
    path("recruitment/cards/<str:candidate_id>/invite-options", yollash.card_invite_options),
    path("recruitment/cards/<str:candidate_id>/live", yollash.card_live),                 # the card's first screen
    path("recruitment/cards/<str:candidate_id>/<str:action>", yollash.card_action),
    path("recruitment/outreach", yollash.queue),
    path("recruitment/outreach/<str:action>", yollash.queue_action),
    path("recruitment/bot/settings", yollash.bot_settings),
    path("recruitment/sources", yollash.sources),
    path("recruitment/sources/create", yollash.source_create),
    path("recruitment/sources/<str:source_id>/<str:action>", yollash.source_action),
    path("recruitment/lessons", yollash.lessons),                                       # «Darslar / Уроки»
    path("recruitment/lessons/<str:lesson_id>/<str:action>", yollash.lesson_action),
    # the reserve from job sites (zaxira/): «Zaxira uchun» vacancies, the sources, the digest, «Zaxiraga qoʻshish»
    path("recruitment/zaxira/profiles", zaxira.profiles),
    path("recruitment/zaxira/profiles/create", zaxira.profile_create),
    path("recruitment/zaxira/profiles/<str:profile_id>", zaxira.profile),
    path("recruitment/zaxira/profiles/<str:profile_id>/matches", zaxira.profile_matches),
    path("recruitment/zaxira/settings", zaxira.settings),
    path("recruitment/zaxira/manual/<str:step>", zaxira.manual),
]
