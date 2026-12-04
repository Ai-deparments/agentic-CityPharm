"""Onboarding lessons (docs/hr-materials.md → Lessons): a lesson for a person or a department, taught by the onboarding
agent for a while, then taken away and tested; the score is the code's.

The recruiting line calls, when a candidate is hired:

    from hrapp.apps.hr.onboarding import start_for_new_hire
    start_for_new_hire(employee_ref, job_title)     # → {"ok": True, "lesson": 12, "status": "waiting", ...}
"""


def start_for_new_hire(employee_ref, job_title=None, **kwargs):
    """See services.start_for_new_hire (imported when called: this package is also imported while Django loads the
    models)."""
    from .services import start_for_new_hire as start
    return start(employee_ref, job_title, **kwargs)
