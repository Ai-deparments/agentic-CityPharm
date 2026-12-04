"""COMPANY_DIR=… ./manage.py hr_search_index [--full] [--status] — the candidate search index by hand.

Never needed for the index to be current: every write re-chunks its candidate and the runtime's `hr-search-index`
thread reconciles (recruitment/candidate_index.py). This is for a deploy step or a check: without arguments the
candidates changed since their chunks were built (and those never chunked); `--full` every candidate by its digest;
`--status` only counts. Prints counts, never a person's data.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Re-chunk the candidates whose searchable text changed (or every one with --full); prints counts only."

    def add_arguments(self, parser):
        parser.add_argument("--full", action="store_true", help="check every candidate by its digest")
        parser.add_argument("--status", action="store_true", help="only count what is indexed and what is behind")

    def handle(self, *args, **options):
        from hrapp.apps.hr.recruitment import candidate_index as index
        from hrapp.apps.hr.recruitment.models import Candidate, CandidateChunk, CandidateSearchState

        using = Candidate.objects.db
        if options["status"]:
            self.stdout.write(f"candidates {Candidate.objects.count()} · indexed {CandidateSearchState.objects.count()} · "
                              f"chunks {CandidateChunk.objects.count()} · behind {len(index.changed(using))}")
            return
        done = index.sweep(using) if options["full"] else index.reconcile(using)
        self.stdout.write(f"checked {done['checked']} · rewritten {done['rewritten']}")
