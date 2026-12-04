"""Every HR model, so Django and makemigrations see them (coordinator-owned; modules own their own models.py)."""

from .core.models import *  # noqa: F401,F403
from .employees.models import *  # noqa: F401,F403
from .attendance.models import *  # noqa: F401,F403
from .time_off.models import *  # noqa: F401,F403
from .payroll.models import *  # noqa: F401,F403
from .recruitment.models import *  # noqa: F401,F403
from .documents.models import *  # noqa: F401,F403
from .comms.models import *  # noqa: F401,F403
from .auth.models import *  # noqa: F401,F403
from .workspace.models import *  # noqa: F401,F403
from .materials.models import *  # noqa: F401,F403
from .onboarding.models import *  # noqa: F401,F403
from .tuzilma.models import *  # noqa: F401,F403
