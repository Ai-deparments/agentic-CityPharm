"""Every address of the web pages and their API, as the pages call them (static/app). Each view states the HTTP
method and the permission it needs (`@methods`, `@requires`); an address not listed here answers 404."""

from django.urls import path, re_path

from .views import (board, business, data, groups, kamera, lists, marketing, monitor, pages, people, roles, seller,
                    setup, staff, taminot)

urlpatterns = [
    # the pages and their files
    path("", pages.page),
    path("monitor", pages.page),
    path("board", pages.page),
    path("index.html", pages.page),
    path("setup", pages.page),
    path("setup/", pages.page),
    path("login", pages.login_page),
    path("login/", pages.login_page),
    path("static/<path:name>", pages.static),

    # the monitor (monitor.view)
    path("api/org", monitor.org),
    path("api/status", monitor.status),
    path("api/monitor/meta", monitor.meta),
    path("api/monitor/feed", monitor.feed),
    path("api/monitor/item", monitor.item),
    path("api/monitor/context", monitor.context),
    path("api/monitor/live", monitor.live),
    path("api/monitor/stats", monitor.stats),
    path("api/monitor/people", monitor.people),
    path("api/monitor/insights", monitor.insights),
    path("api/monitor/costs", monitor.costs),
    path("api/monitor/stream", monitor.stream),

    # the test board (agents.ask)
    path("api/ask", board.ask),
    path("api/events", board.events),

    # the Data pages: connections, documents, spreadsheets, departments
    path("api/data/connections", data.connections),
    path("api/data/connections/check", data.check_connection),
    path("api/data/connections/connect", data.connect),
    path("api/data/connections/keys", data.save_keys),
    path("api/data/connections/mode", data.set_mode),
    path("api/data/connections/signin", data.sign_in),
    path("api/data/connections/switch", data.switch),
    path("api/data/bots/add", data.add_bot),                    # a Telegram bot for one agent (settings.manage)
    path("api/data/bots/remove", data.remove_bot),
    path("api/data/documents", data.documents),
    path("api/data/documents/search", data.search_documents),
    path("api/data/documents/read", data.read_documents),
    path("api/data/documents/upload", data.upload_document),
    path("api/data/documents/delete", data.remove_document),
    path("api/data/sheets", data.sheets),
    re_path(r"^api/data/sheets/(?P<action>preview|check|save|remove|delete)$", data.sheet_change),
    re_path(r"^api/data/sheets/(?P<action>upload|replace)$", data.sheet_upload),
    path("api/data/departments", data.departments),
    path("api/data/departments/apply", data.apply_departments),

    # Bot users (people.manage)
    path("api/people", people.overview),
    path("api/people/owner", people.owner),                  # the owner's Telegram account (people.owner)
    re_path(r"^api/people/(?P<action>grant|change|auto|remove|hide|show)$", people.change),

    # roles: what people hold — whom they may ask, approvals, features (people.manage)
    path("api/roles", roles.overview),
    re_path(r"^api/roles/(?P<action>save|remove|starter)$", roles.change),

    # Telegram groups (people.manage)
    path("api/groups", groups.overview),
    re_path(r"^api/groups/(?P<action>approve|block|unblock|remove|feature)$", groups.change),

    # the staff list and its branches (staff.view to read, staff.manage to change)
    path("api/business", business.overview),
    path("api/business/provider", business.provider),
    path("api/business/provider/check", business.provider_check),
    path("api/business/provider/login", business.provider_login),
    path("api/business/provider/login/code", business.provider_login_code),
    path("api/business/provider/login/cancel", business.provider_login_cancel),
    path("api/business/provider/key", business.provider_key),
    path("api/business/provider/token", business.provider_token),
    path("api/business/provider/disconnect", business.provider_disconnect),
    path("api/business/block", business.block),
    path("api/business/layout", business.layout),
    path("api/business/stream", business.stream),

    # the procurement (Taʼminot) pages: the department engine's numbers (taminot/), read only
    # the Kamera pages: the branches' cameras and the video system's events (demo until a video system is connected)
    path("api/kamera/overview", kamera.overview),
    path("api/kamera/events", kamera.events),
    re_path(r"^api/kamera/drill/(?P<kind>[a-z]+)$", kamera.drill),
    re_path(r"^api/taminot/drill/(?P<kind>[a-z]+)$", taminot.drill),
    re_path(r"^api/taminot/(?P<what>[a-z]+)$", taminot.read),
    # the HR pages inside the monitor: a signed link for this account (services/hr.py)
    path("api/hr-link", taminot.hr_link),
    # the Marketing pages: analytics, messages (the seller desk), connections (docs/marketing.md)
    path("api/marketing/connections", marketing.connections),   # Marketing → Connections (marketing.view)
    path("api/marketing/readiness", marketing.readiness),       # what each brand lacks for ads and posts (marketing.view)
    path("api/marketing/readiness/check", marketing.check_readiness),
    path("api/marketing/seller-bot", marketing.seller_bot),     # the seller's Telegram bot (seller.manage)
    path("api/marketing/brands", marketing.brands),             # each brand's accounts and ids (marketing.view)
    path("api/marketing/brands/save", marketing.save_brand),    # add or change one (settings.manage)
    path("api/marketing/brands/remove", marketing.remove_brand),
    path("api/marketing/brands/check", marketing.check_brand),    # a saved brand checked with Meta (marketing.view)
    path("api/marketing/brands/try", marketing.try_brand),        # a brand as typed, checked before saving (settings.manage)
    re_path(r"^api/marketing/(?P<what>[a-z]+)$", marketing.read),  # the Marketing pages (marketing.view): read only
    # the seller desk: Marketing → Messages (seller.view to read, seller.answer / seller.manage to change)
    re_path(r"^api/seller/(?P<what>overview|conversations|orders|demand|status)$", seller.read),
    re_path(r"^api/seller/conversations/(?P<cid>\d{1,12})$", seller.conversation),
    re_path(r"^api/seller/conversations/(?P<cid>\d{1,12})/picture$", seller.picture),   # before the other actions
    re_path(r"^api/seller/conversations/(?P<cid>\d{1,12})/(?P<action>[a-z]+)$", seller.act),
    re_path(r"^api/seller/orders/(?P<oid>\d{1,12})/status$", seller.order_status),
    re_path(r"^api/seller/media/(?P<mid>\d{1,15})/(?P<n>\d{1,2})$", seller.media),
    path("api/seller/ai", seller.set_ai),
    path("api/seller/testing", seller.set_testing),
    path("api/seller/reply-delay", seller.set_reply_delay),        # the wait before answering (seller.manage)
    path("api/seller/lead-notify", seller.lead_notify),            # who is told of new leads (seller.view)
    path("api/seller/lead-notify/set", seller.set_lead_notify),    # another account (seller.manage)
    path("api/seller/lead-notify/test", seller.test_lead_notify),
    path("api/seller/testers", seller.add_tester),
    re_path(r"^api/seller/testers/(?P<tid>\d{1,12})/remove$", seller.remove_tester),
    path("api/lists/xlsx", lists.list_xlsx),                       # a list on a page (the seller's leads), as Excel

    path("api/staff", staff.overview),
    re_path(r"^api/staff/(?P<action>add|change|leave|back|invite|unbind|hours_cancel)$", staff.change),
    re_path(r"^api/staff/branches/(?P<action>add|change|remove)$", staff.branch),
    re_path(r"^api/staff/import/(?P<action>preview|apply)$", staff.upload),

    # the setup page (on the server only: core.middleware)
    path("api/setup/overview", setup.overview),
    path("api/setup/doctor", setup.doctor),
    path("api/setup/logs", setup.logs),
    path("api/setup/events", setup.events),
    path("api/setup/backups", setup.backups),
    path("api/setup/step", setup.step),
    path("api/setup/answer", setup.answer_step),
    path("api/setup/cancel", setup.cancel),
    path("api/setup/service", setup.service),
    path("api/setup/documents/delete", setup.remove_document),
    path("api/setup/license", setup.upload_license),
    path("api/setup/company", setup.upload_company),
    path("api/setup/documents", setup.upload_document),
    path("api/setup/accounts", setup.first_accounts),
]
