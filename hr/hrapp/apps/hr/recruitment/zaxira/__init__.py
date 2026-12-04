"""The reserve from job sites (04.12; docs/hr-rezerv.md).

    sites/       one adapter per resume source (hh.uz through its official API; public pages only where the site's
                 robots.txt and terms allow it), each with HR's switch and its own limits in code
    collect.py   the run: the enabled adapters → the reserve, one person once (dedupe.py)
    score.py     how well a reserve person fits a «Zaxira uchun» vacancy or an open one: rules in code, and why
    digest.py    the daily top in the HR bot at 18:00 (a setting) with «Soʻrov oʻtkazish» / «Keyingisi» / «Kerak emas»
    service.py   the cabinet's side: «Zaxira uchun» vacancies, the sources' switches, the digest's settings
"""
